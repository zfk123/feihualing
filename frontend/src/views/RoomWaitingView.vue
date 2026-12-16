<template>
  <div class="page narrow">
    <div v-if="loadError" class="panel">
      <el-result icon="warning" title="无法进入房间" :sub-title="loadError">
        <template #extra>
          <el-button type="primary" @click="$router.push('/lobby')">返回大厅</el-button>
        </template>
      </el-result>
    </div>

    <template v-else-if="room">
      <div class="page-head">
        <div>
          <h2 class="page-title">{{ room.room_name }}</h2>
          <p class="page-subtitle">
            房间号 {{ room.id }} ·
            <el-tag size="small" :type="ROOM_STATUS_TAG_TYPES[room.status] || 'info'">
              {{ ROOM_STATUS_LABELS[room.status] || room.status }}
            </el-tag>
          </p>
        </div>
        <div class="head-actions">
          <el-button v-if="isHost" :icon="Setting" :disabled="room.status !== 'WAITING'" @click="openEdit">
            修改设置
          </el-button>
          <el-button
            v-if="isHost"
            type="primary"
            :icon="VideoPlay"
            :loading="starting"
            :disabled="room.status !== 'WAITING'"
            @click="startGame"
          >
            开始游戏
          </el-button>
          <el-button type="danger" plain @click="leaveRoom">离开房间</el-button>
        </div>
      </div>

      <div class="waiting-grid">
        <div class="panel">
          <h3 class="section-title">对局玩家（{{ room.player_count }}/2）</h3>
          <div class="seat-list">
            <div v-for="i in 2" :key="i" class="seat" :class="{ filled: !!room.players[i - 1] }">
              <template v-if="room.players[i - 1]">
                <span class="seat-avatar poem-text">诗</span>
                <div class="seat-info">
                  <div class="seat-name">
                    {{ room.players[i - 1].username }}
                    <el-tag v-if="room.players[i - 1].is_host" size="small" type="warning">房主</el-tag>
                    <el-tag v-if="room.players[i - 1].is_bot" size="small" type="info">机器人</el-tag>
                    <el-tag v-if="room.players[i - 1].id === auth.userId" size="small">我</el-tag>
                  </div>
                  <div class="muted small">
                    {{ room.players[i - 1].is_bot ? '机器人陪练已入座，等待房主开始' : '已入座，等待开局' }}
                  </div>
                </div>
                <el-tag type="success" effect="plain">就绪</el-tag>
              </template>
              <template v-else>
                <span class="seat-avatar empty">?</span>
                <div class="seat-info">
                  <div class="seat-name muted">等待玩家加入…</div>
                  <div class="muted small">可在大厅找到本房间并加入</div>
                </div>
              </template>
            </div>
          </div>
          <p v-if="isHost && room.player_count < 2" class="muted small waiting-tip">
            第二位玩家加入后即可点击「开始游戏」
          </p>
          <p v-else-if="isHost && hasBot" class="muted small waiting-tip">
            机器人已就座，点击「开始游戏」进入对局
          </p>
          <p v-else-if="!isHost && room.player_count >= 2" class="muted small waiting-tip">
            双方已就绪，等待房主开始游戏…
          </p>
        </div>

        <div class="panel">
          <h3 class="section-title">房间设置</h3>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="令字模式">
              {{ room.keyword_mode === 'CUSTOM' ? '自定义令字' : '随机令字' }}
            </el-descriptions-item>
            <el-descriptions-item v-if="room.keyword_mode === 'CUSTOM'" label="自定义令字">
              <span class="keyword-seal small-seal">{{ room.custom_keyword }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="回合时限">{{ room.timeout_seconds }} 秒</el-descriptions-item>
            <el-descriptions-item label="创建时间">{{ formatTime(room.created_at) }}</el-descriptions-item>
          </el-descriptions>
          <p class="muted small hint">
            开局后系统随机确定先手。每回合须在时限内提交包含令字的真实古诗词句，超时、放弃、错句或重复均判负。
          </p>
        </div>
      </div>

      <el-dialog v-model="editVisible" title="修改房间设置" width="480px">
        <el-form ref="editFormRef" :model="editForm" :rules="editRules" label-width="96px">
          <el-form-item label="房间名称" prop="room_name">
            <el-input v-model="editForm.room_name" maxlength="30" show-word-limit />
          </el-form-item>
          <el-form-item label="令字模式">
            <el-radio-group v-model="editForm.keyword_mode">
              <el-radio value="RANDOM">随机令字</el-radio>
              <el-radio value="CUSTOM">自定义令字</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item v-if="editForm.keyword_mode === 'CUSTOM'" label="自定义令字" prop="custom_keyword">
            <el-input v-model="editForm.custom_keyword" maxlength="1" style="width: 140px" placeholder="单个汉字" />
          </el-form-item>
          <el-form-item label="回合时限">
            <el-select v-model="editForm.timeout_seconds" style="width: 140px">
              <el-option v-for="sec in timeoutOptions" :key="sec" :label="`${sec} 秒`" :value="sec" />
            </el-select>
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="editVisible = false">取消</el-button>
          <el-button type="primary" :loading="saving" @click="saveEdit">保存</el-button>
        </template>
      </el-dialog>
    </template>

    <div v-else class="panel">
      <el-skeleton :rows="5" animated />
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Setting, VideoPlay } from '@element-plus/icons-vue'
import { gameApi, poemApi, roomApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { connectSocket } from '@/utils/socket'
import { ROOM_STATUS_LABELS, ROOM_STATUS_TAG_TYPES, formatTime } from '@/utils/format'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const roomId = Number(route.params.id)

const room = ref(null)
const loadError = ref('')
const starting = ref(false)
const editVisible = ref(false)
const saving = ref(false)
const timeoutOptions = [30, 45, 60, 75, 90, 105, 120]
const editForm = reactive({ room_name: '', keyword_mode: 'RANDOM', custom_keyword: '', timeout_seconds: 60 })
const editFormRef = ref()
const editRules = {
  room_name: [
    {
      validator: (_r, value, callback) => {
        const v = (value || '').trim()
        if (v.length < 2 || v.length > 30) callback(new Error('房间名称长度需为 2~30 个字符'))
        else if (!/^[一-鿿A-Za-z0-9]+$/.test(v)) callback(new Error('房间名称只能包含中文、英文和数字'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  custom_keyword: [
    {
      async validator(_r, value) {
        if (editForm.keyword_mode !== 'CUSTOM') return
        const v = (value || '').trim()
        if (!v || !/^[一-鿿]$/.test(v)) throw new Error('自定义令字必须是单个汉字')
        let data
        try {
          data = await poemApi.keywords({ search: v, playable_only: 'true', page_size: 1 })
        } catch (e) {
          throw new Error('令字库校验失败，请稍后重试')
        }
        const inLib = (data.items || []).some((it) => it.character === v && it.is_playable)
        if (!inLib) throw new Error(`「${v}」不在合法令字库中，请重新输入`)
      },
      trigger: 'blur',
    },
  ],
}

const isHost = computed(() => !!room.value && auth.userId === room.value.host?.id)
const isMember = computed(() => !!room.value?.players?.some((p) => p.id === auth.userId))
const hasBot = computed(() => !!room.value?.players?.some((p) => p.is_bot))

let socket = null
const handlers = {}
// 跳转到对局/大厅/被解散等主动离开场景时置 true，避免卸载时再触发自动离开
let skipAutoLeave = false

function cleanup() {
  if (socket) {
    for (const [evt, fn] of Object.entries(handlers)) socket.off(evt, fn)
  }
  socket = null
}

function applyRoom(data) {
  if (!data || data.id !== roomId) return
  room.value = data
  if (data.status === 'CLOSED') {
    skipAutoLeave = true
    ElMessage.warning('房间已关闭')
    cleanup()
    router.replace('/lobby')
  } else if (data.status === 'FINISHED') {
    skipAutoLeave = true
    cleanup()
    router.replace('/lobby')
  }
}

function handleStateSync(payload) {
  if (!payload) return
  if (payload.room) applyRoom(payload.room)
  const game = (payload.games || []).find((g) => g.room_id === roomId && g.status === 'PLAYING')
  if (game) {
    skipAutoLeave = true
    cleanup()
    router.replace(`/games/${game.id}`)
  }
}

function handleGameStarted(payload) {
  if (payload && payload.room_id === roomId) {
    skipAutoLeave = true
    cleanup()
    router.replace(`/games/${payload.game_id}`)
  }
}

function connectSocketToRoom() {
  if (!auth.token) return
  socket = connectSocket(auth.token)
  handlers.connect = () => socket.emit('join_room', { room_id: roomId })
  handlers.state_sync = handleStateSync
  handlers.game_started = handleGameStarted
  handlers.player_joined = (p) => applyRoom(p?.room)
  handlers.player_left = (p) => applyRoom(p?.room)
  handlers.room_updated = (p) => applyRoom(p?.room)
  for (const [evt, fn] of Object.entries(handlers)) socket.on(evt, fn)
  if (socket.connected) socket.emit('join_room', { room_id: roomId })
}

async function loadRoom() {
  try {
    let data = await roomApi.detail(roomId)
    const joined = data.players?.some((p) => p.id === auth.userId)
    if (!joined) {
      if (data.status !== 'WAITING') {
        loadError.value = '房间不在等待状态，无法加入'
        return
      }
      if (data.player_count >= 2) {
        loadError.value = '房间人数已满，无法加入'
        return
      }
      data = await roomApi.join(roomId)
    }
    if (data.status === 'PLAYING') {
      const games = await gameApi.list({ page: 1, page_size: 5 })
      const active = (games.items || []).find((g) => g.room_id === roomId && g.status === 'PLAYING')
      if (active) {
        router.replace(`/games/${active.id}`)
        return
      }
    }
    if (data.status === 'FINISHED') {
      ElMessage.info('该房间的对局已结束')
      router.replace('/lobby')
      return
    }
    if (data.status === 'CLOSED') {
      ElMessage.warning('房间已关闭')
      router.replace('/lobby')
      return
    }
    room.value = data
    connectSocketToRoom()
  } catch (e) {
    loadError.value = e.message || '加载房间失败'
  }
}

async function refreshRoom() {
  try {
    room.value = await roomApi.detail(roomId)
  } catch (e) {
    // 忽略刷新失败
  }
}

async function startGame() {
  if (!room.value) return
  if (room.value.status !== 'WAITING') {
    ElMessage.warning('房间已不在等待状态，已为你刷新')
    await refreshRoom()
    return
  }
  if (room.value.player_count < 2) {
    ElMessage.warning('需要两名玩家才能开始游戏，请等待对手加入')
    return
  }
  starting.value = true
  try {
    const data = await roomApi.start(roomId)
    skipAutoLeave = true
    cleanup()
    router.replace(`/games/${data.game_id}`)
  } catch (e) {
    if (e.code === 2004) {
      ElMessage.warning('你不是该房间的房主（登录身份可能已变化），已为你刷新房间状态')
      try {
        await auth.fetchMe()
      } catch (err) {
        // 忽略身份刷新失败
      }
    } else if (e.code === 2008) {
      ElMessage.warning('需要两名玩家才能开始游戏，请等待对手加入')
    } else if (e.code === 2003) {
      ElMessage.warning('房间状态已变化，已为你刷新')
    } else {
      ElMessage.error(e.message || '开始游戏失败')
    }
    await refreshRoom()
  } finally {
    starting.value = false
  }
}

async function leaveRoom() {
  const solo = (room.value?.player_count || 0) <= 1
  let message = '确定要离开房间吗？离开后若房间内没有其他玩家，房间将自动解散。'
  if (isHost.value && room.value?.status === 'WAITING') {
    message = solo
      ? '你是房主，离开后房间将自动解散，确定要离开吗？'
      : '你是房主，离开后房主将移交给另一位玩家，确定要离开吗？'
  }
  try {
    await ElMessageBox.confirm(message, '离开房间', {
      confirmButtonText: '确定离开',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch (e) {
    return
  }
  try {
    await roomApi.leave(roomId)
  } catch (e) {
    if (e.code !== 2001) ElMessage.error(e.message || '离开房间失败')
  }
  skipAutoLeave = true
  cleanup()
  router.push('/lobby')
}

function openEdit() {
  editForm.room_name = room.value.room_name
  editForm.keyword_mode = room.value.keyword_mode
  editForm.custom_keyword = room.value.custom_keyword || ''
  editForm.timeout_seconds = room.value.timeout_seconds
  editVisible.value = true
  nextTick(() => editFormRef.value?.clearValidate())
}

async function saveEdit() {
  if (editFormRef.value) {
    const valid = await editFormRef.value.validate().catch(() => false)
    if (!valid) return
  }
  saving.value = true
  try {
    const payload = {
      room_name: editForm.room_name.trim(),
      keyword_mode: editForm.keyword_mode,
      timeout_seconds: editForm.timeout_seconds,
    }
    if (editForm.keyword_mode === 'CUSTOM') {
      payload.custom_keyword = (editForm.custom_keyword || '').trim()
    }
    room.value = await roomApi.update(roomId, payload)
    editVisible.value = false
    ElMessage.success('房间设置已更新')
  } catch (e) {
    ElMessage.error(e.message || '更新失败')
  } finally {
    saving.value = false
  }
}

onMounted(loadRoom)
onBeforeUnmount(() => {
  cleanup()
  // 通过导航等方式离开等待页（而非点击“离开房间/开始游戏”）时，自动退出等待房间；
  // 最后一名玩家离开后房间将被服务器自动解散。
  if (!skipAutoLeave && room.value?.status === 'WAITING' && isMember.value) {
    roomApi.leave(roomId).catch(() => {})
  }
})
</script>

<style scoped>
.narrow {
  max-width: 960px;
}

.head-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.waiting-grid {
  display: grid;
  grid-template-columns: 1.2fr 1fr;
  gap: 16px;
}

@media (max-width: 800px) {
  .waiting-grid {
    grid-template-columns: 1fr;
  }
}

.seat-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.seat {
  display: flex;
  align-items: center;
  gap: 14px;
  border: 1px dashed var(--line);
  border-radius: 10px;
  padding: 14px 16px;
}

.seat.filled {
  border-style: solid;
  background: #fbf7ec;
}

.seat-avatar {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: var(--accent);
  color: #fff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  font-weight: 700;
  flex-shrink: 0;
}

.seat-avatar.empty {
  background: var(--paper-deep);
  color: var(--ink-soft);
}

.seat-info {
  flex: 1;
}

.seat-name {
  font-weight: 600;
  margin-bottom: 2px;
  display: flex;
  align-items: center;
  gap: 6px;
}

.small-seal {
  width: 32px;
  height: 32px;
  font-size: 18px;
  border-radius: 6px;
}

.hint {
  margin: 14px 0 0;
  line-height: 1.7;
}

.waiting-tip {
  margin: 14px 0 0;
}
</style>
