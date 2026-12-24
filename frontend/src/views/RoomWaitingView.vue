<template>
  <div class="page narrow room-page">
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
          <div class="page-subtitle room-meta">
            <span class="meta-pill">房间号 {{ room.id }}</span>
            <el-tag size="small" :type="ROOM_STATUS_TAG_TYPES[room.status] || 'info'" effect="plain">
              {{ ROOM_STATUS_LABELS[room.status] || room.status }}
            </el-tag>
            <span class="meta-pill">{{ room.keyword_mode === 'CUSTOM' ? '自定义令字' : '随机令字' }}</span>
            <span class="meta-pill">每回合 {{ room.timeout_seconds }} 秒</span>
            <span v-if="hasBot" class="meta-pill">
              机器人难度：{{ BOT_DIFFICULTY_LABELS[room.bot_difficulty] || '普通' }}
            </span>
          </div>
        </div>
        <div class="head-actions">
          <el-button
            v-if="canInviteBot"
            type="primary"
            plain
            :icon="MagicStick"
            @click="openInviteDialog"
          >
            邀请机器人
          </el-button>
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
          <el-button type="danger" plain :icon="Close" @click="leaveRoom">离开房间</el-button>
        </div>
      </div>

      <div class="waiting-grid">
        <section class="panel seats-panel" aria-labelledby="seats-title">
          <h3 id="seats-title" class="section-title">对局玩家（{{ room.player_count }}/2）</h3>
          <div class="seat-list">
            <div v-for="i in 2" :key="i" class="seat" :class="{ filled: !!room.players[i - 1] }">
              <template v-if="room.players[i - 1]">
                <UserAvatar :user="room.players[i - 1]" :size="46" />
                <div class="seat-info">
                  <div class="seat-name">
                    {{ room.players[i - 1].username }}
                    <el-tag v-if="room.players[i - 1].is_host" size="small" type="warning" effect="plain">房主</el-tag>
                    <el-tag v-if="room.players[i - 1].is_bot" size="small" type="info">机器人</el-tag>
                    <el-tag v-if="room.players[i - 1].id === auth.userId" size="small" effect="plain">我</el-tag>
                  </div>
                  <div class="muted small seat-sub">
                    {{ room.players[i - 1].is_bot ? `机器人 · ${BOT_DIFFICULTY_LABELS[room.bot_difficulty] || '普通'}难度，等待房主开始` : '等待开局' }}
                  </div>
                </div>
                <el-tag type="success" effect="plain" class="ready-tag">就绪</el-tag>
              </template>
              <template v-else>
                <span class="seat-avatar empty">
                  <el-icon><Plus /></el-icon>
                </span>
                <div class="seat-info">
                  <div class="seat-name muted">等待玩家加入…</div>
                </div>
              </template>
            </div>
          </div>

          <p v-if="isHost && room.player_count < 2" class="waiting-tip">
            <el-icon><InfoFilled /></el-icon>
            <span>等待第二位玩家加入，也可以点击「邀请机器人」</span>
          </p>
          <p v-else-if="isHost && hasBot" class="waiting-tip">
            <el-icon><CircleCheck /></el-icon>
            <span>机器人已就座（{{ BOT_DIFFICULTY_LABELS[room.bot_difficulty] || '普通' }}难度），可以开始游戏</span>
          </p>
          <p v-else-if="!isHost && room.player_count >= 2" class="waiting-tip">
            <el-icon><Clock /></el-icon>
            <span>等待房主开始游戏</span>
          </p>
        </section>

        <section class="panel settings-panel" aria-labelledby="settings-title">
          <h3 id="settings-title" class="section-title">房间设置</h3>
          <el-descriptions :column="1" border class="settings-desc">
            <el-descriptions-item label="令字模式">
              {{ room.keyword_mode === 'CUSTOM' ? '自定义令字' : '随机令字' }}
            </el-descriptions-item>
            <el-descriptions-item v-if="room.keyword_mode === 'CUSTOM'" label="自定义令字">
              <span class="keyword-seal small-seal poem-text">{{ room.custom_keyword }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="回合时限">{{ room.timeout_seconds }} 秒</el-descriptions-item>
            <el-descriptions-item v-if="hasBot" label="机器人难度">
              {{ BOT_DIFFICULTY_LABELS[room.bot_difficulty] || '普通' }}（每局最多作答 {{ botDifficultyMaxMoves[room.bot_difficulty] || 5 }} 句）
            </el-descriptions-item>
            <el-descriptions-item label="创建时间">{{ formatTime(room.created_at) }}</el-descriptions-item>
          </el-descriptions>
        </section>
      </div>

      <el-dialog v-model="editVisible" title="修改房间设置" width="min(480px, 92vw)">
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
          <el-form-item v-if="hasBot" label="机器人难度">
            <el-radio-group v-model="editForm.bot_difficulty">
              <el-radio v-for="opt in botDifficultyOptions" :key="opt.value" :value="opt.value">
                {{ opt.label }}
              </el-radio>
            </el-radio-group>
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="editVisible = false">取消</el-button>
          <el-button type="primary" :loading="saving" @click="saveEdit">保存</el-button>
        </template>
      </el-dialog>

      <el-dialog
        v-model="inviteVisible"
        title="邀请机器人"
        width="min(460px, calc(100vw - 32px))"
        align-center
        append-to-body
        modal-class="invite-dialog-overlay"
        class="invite-dialog"
        :close-on-click-modal="!addingBot"
        :close-on-press-escape="!addingBot"
      >
        <p class="muted small invite-tip">选择机器人难度，难度决定机器人本局最多可作答的诗句数量。</p>
        <el-radio-group v-model="inviteDifficulty" class="difficulty-list">
          <el-radio
            v-for="opt in botDifficultyOptions"
            :key="opt.value"
            :value="opt.value"
            border
            class="difficulty-option"
          >
            <span class="difficulty-text">
              <span class="difficulty-label">{{ opt.label }}</span>
              <span class="muted small">{{ opt.desc }}</span>
            </span>
          </el-radio>
        </el-radio-group>
        <template #footer>
          <el-button @click="inviteVisible = false">取消</el-button>
          <el-button type="primary" :loading="addingBot" @click="confirmInviteBot">邀请入座</el-button>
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
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  CircleCheck,
  Clock,
  Close,
  InfoFilled,
  MagicStick,
  Plus,
  Setting,
  VideoPlay,
} from '@element-plus/icons-vue'
import { gameApi, poemApi, roomApi } from '@/api'
import UserAvatar from '@/components/UserAvatar.vue'
import { useAuthStore } from '@/stores/auth'
import { connectSocket } from '@/utils/socket'
import {
  BOT_DIFFICULTY_LABELS,
  ROOM_STATUS_LABELS,
  ROOM_STATUS_TAG_TYPES,
  formatTime,
} from '@/utils/format'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const roomId = Number(route.params.id)

const room = ref(null)
const loadError = ref('')
const starting = ref(false)
const addingBot = ref(false)
const inviteVisible = ref(false)
const inviteDifficulty = ref('NORMAL')
const editVisible = ref(false)
const saving = ref(false)
const timeoutOptions = [30, 45, 60, 75, 90, 105, 120]
const botDifficultyOptions = [
  { value: 'EASY', label: '简单', desc: '机器人最多答 3 句，耗尽后认输' },
  { value: 'NORMAL', label: '普通', desc: '机器人最多答 5 句，耗尽后认输' },
  { value: 'HARD', label: '困难', desc: '机器人最多答 8 句，耗尽后认输' },
]
const botDifficultyMaxMoves = { EASY: 3, NORMAL: 5, HARD: 8 }
const editForm = reactive({
  room_name: '', keyword_mode: 'RANDOM', custom_keyword: '',
  timeout_seconds: 60, bot_difficulty: 'NORMAL',
})
const editFormRef = ref()
const editRules = {
  room_name: [
    {
      validator: (_r, value, callback) => {
        const v = (value || '').trim()
        if (v.length < 2 || v.length > 30) callback(new Error('房间名称需为 2~30 个字符'))
        else if (!/^[一-鿿A-Za-z0-9]+$/.test(v)) callback(new Error('房间名称仅限中文、英文和数字'))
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
        if (!v || !/^[一-鿿]$/.test(v)) throw new Error('自定义令字须为单个汉字')
        let data
        try {
          data = await poemApi.keywords({ search: v, playable_only: 'true', page_size: 1 })
        } catch (e) {
          throw new Error('令字库校验失败，请重试')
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
const canInviteBot = computed(
  () => isHost.value && room.value?.status === 'WAITING'
    && !hasBot.value && (room.value?.player_count || 0) < 2,
)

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
        loadError.value = '房间已开始或已结束'
        return
      }
      if (data.player_count >= 2) {
        loadError.value = '房间人数已满'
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
      ElMessage.info('对局已结束')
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
    ElMessage.warning('房间状态已变化')
    await refreshRoom()
    return
  }
  if (room.value.player_count < 2) {
    ElMessage.warning('需要两名玩家才能开始游戏')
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
      ElMessage.warning('仅房主可开始游戏')
      try {
        await auth.fetchMe()
      } catch (err) {
        // 忽略身份刷新失败
      }
    } else if (e.code === 2008) {
      ElMessage.warning('需要两名玩家才能开始游戏')
    } else if (e.code === 2003) {
      ElMessage.warning('房间状态已变化')
    } else {
      ElMessage.error(e.message || '开始游戏失败')
    }
    await refreshRoom()
  } finally {
    starting.value = false
  }
}

function openInviteDialog() {
  if (!room.value || addingBot.value) return
  inviteDifficulty.value = 'NORMAL'
  inviteVisible.value = true
}

async function confirmInviteBot() {
  if (!room.value || addingBot.value) return
  addingBot.value = true
  try {
    room.value = await roomApi.addBot(roomId, { difficulty: inviteDifficulty.value })
    inviteVisible.value = false
    ElMessage.success(`机器人已入座（${BOT_DIFFICULTY_LABELS[inviteDifficulty.value] || '普通'}）`)
  } catch (e) {
    if (e.code === 2002) ElMessage.warning('房间人数已满，无法邀请机器人')
    else if (e.code === 2003) ElMessage.warning('当前房间状态无法邀请机器人')
    else if (e.code === 2004) ElMessage.warning('仅房主可邀请机器人')
    else ElMessage.error(e.message || '邀请机器人失败')
    await refreshRoom()
  } finally {
    addingBot.value = false
  }
}

function leaveConfirmMessage() {
  const solo = (room.value?.player_count || 0) <= 1
  let message = '确定离开房间？'
  if (isHost.value && room.value?.status === 'WAITING') {
    message = solo
      ? '你是房主，离开后房间将自动解散，确定离开？'
      : '你是房主，离开后房主将移交给对方，确定离开？'
  }
  return message
}

async function confirmLeaveRoom() {
  try {
    await ElMessageBox.confirm(leaveConfirmMessage(), '离开房间', {
      confirmButtonText: '确定离开',
      cancelButtonText: '取消',
      type: 'warning',
    })
    return true
  } catch (e) {
    return false
  }
}

async function leaveRoomSilently() {
  try {
    await roomApi.leave(roomId)
  } catch (e) {
    if (e.code !== 2001) ElMessage.error(e.message || '离开房间失败')
  }
  skipAutoLeave = true
  cleanup()
}

async function leaveRoom() {
  if (!(await confirmLeaveRoom())) return
  await leaveRoomSilently()
  router.push('/lobby')
}

function openEdit() {
  editForm.room_name = room.value.room_name
  editForm.keyword_mode = room.value.keyword_mode
  editForm.custom_keyword = room.value.custom_keyword || ''
  editForm.timeout_seconds = room.value.timeout_seconds
  editForm.bot_difficulty = room.value.bot_difficulty || 'NORMAL'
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
    if (hasBot.value) {
      payload.bot_difficulty = editForm.bot_difficulty
    }
    room.value = await roomApi.update(roomId, payload)
    editVisible.value = false
    ElMessage.success('设置已保存')
  } catch (e) {
    ElMessage.error(e.message || '更新失败')
  } finally {
    saving.value = false
  }
}

onMounted(loadRoom)

onBeforeRouteLeave(async () => {
  // 在房间等待页点击导航栏链接等路由跳转时，弹出与「离开房间」相同的确认框；
  // 确认后退出房间再进入目标页面，取消则留在房间。
  if (skipAutoLeave || !room.value || room.value.status !== 'WAITING' || !isMember.value) {
    return true
  }
  if (!(await confirmLeaveRoom())) return false
  await leaveRoomSilently()
  return true
})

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
.room-page {
  max-width: 1020px;
}

.room-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
}

.meta-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--card-soft);
  border: 1px solid var(--line);
  font-size: 12px;
  color: var(--ink-soft);
}

.head-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.waiting-grid {
  display: grid;
  grid-template-columns: 1.15fr 0.85fr;
  gap: 16px;
  align-items: start;
}

.seats-panel {
  padding: 22px;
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
  border: 1px dashed var(--line-strong);
  border-radius: var(--radius-md);
  padding: 15px 16px;
  background: var(--card-soft);
  transition: border-color 0.2s ease, background 0.2s ease, box-shadow 0.2s ease;
}

.seat.filled {
  border-style: solid;
  border-color: var(--line);
  background: linear-gradient(150deg, #fffdf7, #fbf6ea);
  box-shadow: var(--shadow-sm);
}

.seat-avatar {
  width: 46px;
  height: 46px;
  border-radius: 50%;
  background: linear-gradient(155deg, #b9543f, var(--accent));
  color: #fff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  font-weight: 700;
  flex-shrink: 0;
  box-shadow: 0 3px 8px rgba(159, 58, 43, 0.24);
}

.seat-avatar.empty {
  background: var(--paper-deep);
  color: var(--ink-faint);
  box-shadow: none;
  font-size: 20px;
}

.seat-info {
  flex: 1;
  min-width: 0;
}

.seat-name {
  font-weight: 600;
  margin-bottom: 2px;
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 15px;
}

.seat-sub {
  line-height: 1.5;
}

.ready-tag {
  flex-shrink: 0;
}

.waiting-tip {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 16px 0 0;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  background: var(--accent-wash);
  border: 1px solid rgba(159, 58, 43, 0.16);
  color: var(--accent-strong);
  font-size: 13px;
  line-height: 1.6;
}

.settings-desc {
  margin-bottom: 12px;
}

.small-seal {
  width: 34px;
  height: 34px;
  font-size: 19px;
  border-radius: 7px;
}

.hint {
  margin: 14px 0 0;
  line-height: 1.75;
  padding-top: 12px;
  border-top: 1px dashed var(--line);
}

.invite-tip {
  margin: 0 0 14px;
  line-height: 1.7;
}

/* 邀请机器人弹窗：视口居中显示，内容超出时仅滚动弹窗主体，避免底部被遮挡 */
:global(.invite-dialog-overlay .el-overlay-dialog) {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  box-sizing: border-box;
}

:global(.invite-dialog-overlay .el-dialog.invite-dialog) {
  display: flex;
  flex-direction: column;
  margin: auto;
  padding: 0;
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px);
  overflow: hidden;
}

:global(.invite-dialog-overlay .invite-dialog .el-dialog__header),
:global(.invite-dialog-overlay .invite-dialog .el-dialog__footer) {
  flex: 0 0 auto;
}

:global(.invite-dialog-overlay .invite-dialog .el-dialog__body) {
  flex: 1 1 auto;
  min-height: 0;
  max-height: none;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 16px 22px;
}

.difficulty-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 100%;
}

.difficulty-option {
  margin: 0;
  width: 100%;
  height: auto;
  min-height: 64px;
  padding: 12px 14px;
  align-items: flex-start;
  box-sizing: border-box;
  white-space: normal;
  transition: border-color 0.2s ease, background-color 0.2s ease, box-shadow 0.2s ease;
}

.difficulty-option:hover {
  border-color: var(--accent-soft);
}

.difficulty-option.is-checked {
  background: var(--accent-wash);
  border-color: var(--accent);
  box-shadow: 0 0 0 2px rgba(159, 58, 43, 0.1);
}

.difficulty-option :deep(.el-radio__input) {
  margin-top: 3px;
  flex-shrink: 0;
}

.difficulty-option :deep(.el-radio__label) {
  padding-left: 10px;
  white-space: normal;
  line-height: 1.5;
  min-width: 0;
}

.difficulty-text {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  width: 100%;
}

.difficulty-label {
  font-size: 15px;
  font-weight: 600;
  color: var(--ink);
}

@media (max-width: 820px) {
  .waiting-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 520px) {
  .seat {
    padding: 12px;
    gap: 10px;
  }

  .seat-avatar {
    width: 40px;
    height: 40px;
    font-size: 18px;
  }

  .ready-tag {
    display: none;
  }
}
</style>
