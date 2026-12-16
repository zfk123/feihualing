<template>
  <div class="page battle-page">
    <div v-if="errorMsg" class="panel">
      <el-result icon="warning" title="无法进入对局" :sub-title="errorMsg">
        <template #extra>
          <el-button type="primary" @click="$router.push('/lobby')">返回大厅</el-button>
        </template>
      </el-result>
    </div>

    <template v-else-if="game">
      <!-- 顶部：房间 / 令字 / 倒计时 -->
      <div class="battle-top panel">
        <div class="top-room">
          <div class="room-name poem-text">{{ game.room_name }}</div>
          <div class="muted small">
            第 {{ game.turn_number }} 回合 · 时限 {{ game.timeout_seconds }} 秒
            <el-tag v-if="game.status === 'FINISHED'" size="small" type="info">已结束</el-tag>
          </div>
        </div>
        <div class="top-keyword">
          <span class="keyword-label muted">本局令字</span>
          <span class="keyword-seal big">{{ game.keyword }}</span>
        </div>
        <div class="top-countdown" aria-live="polite">
          <el-progress
            type="circle"
            :percentage="progressPercent"
            :width="88"
            :stroke-width="8"
            :color="ringColor"
          >
            <template #default>
              <div class="ring-inner">
                <span class="ring-num" :class="{ warning: isWarning }">{{ remainingSeconds }}</span>
                <span class="ring-unit">秒</span>
              </div>
            </template>
          </el-progress>
        </div>
      </div>

      <!-- 双方玩家 -->
      <div class="players-row">
        <div
          v-for="p in players"
          :key="p.id"
          class="player-card panel"
          :class="{
            active: game.status === 'PLAYING' && game.current_player_id === p.id,
            me: p.id === auth.userId,
            winner: game.status === 'FINISHED' && game.winner_id === p.id,
            loser: game.status === 'FINISHED' && game.loser_id === p.id,
          }"
        >
          <div class="player-name">
            {{ p.username }}
            <el-tag v-if="p.is_bot" size="small" type="info">机器人</el-tag>
            <el-tag v-if="p.id === auth.userId" size="small">我</el-tag>
          </div>
          <div class="player-status">
            <template v-if="game.status === 'PLAYING'">
              <el-tag v-if="game.current_player_id === p.id" type="warning" effect="dark">
                思考中…
              </el-tag>
              <span v-else class="muted small">等待对方作答</span>
            </template>
            <template v-else>
              <el-tag v-if="game.winner_id === p.id" type="success" effect="dark">获胜</el-tag>
              <el-tag v-else type="danger">落败</el-tag>
            </template>
          </div>
        </div>
      </div>

      <!-- 主区域：诗句流 + 输入 -->
      <div class="battle-main">
        <div class="panel moves-panel">
          <h3 class="section-title">已提交诗句</h3>
          <el-empty v-if="!moves.length" description="还没有人提交诗句，先手请作答" :image-size="70" />
          <div
            v-for="m in moves"
            :key="m.id"
            class="move-item"
            :class="{ invalid: !m.is_valid, mine: m.player_id === auth.userId }"
          >
            <div class="move-head">
              <span class="move-player">{{ m.player?.username }}</span>
              <el-tag v-if="m.player?.is_bot" size="small" type="info">机器人</el-tag>
              <span class="move-turn muted">第 {{ m.turn_number }} 回合</span>
              <el-tag size="small" :type="m.is_valid ? 'success' : 'danger'">
                {{ m.is_valid ? '有效' : (MISTAKE_TYPE_LABELS[m.error_type] || '无效') }}
              </el-tag>
            </div>
            <div class="move-text poem-text">{{ m.submitted_text }}</div>
            <div v-if="m.poem" class="move-meta">
              —— {{ m.poem.author }}《{{ m.poem.title }}》
              <span v-if="m.poem.dynasty" class="muted"> · {{ m.poem.dynasty }}</span>
              <span v-if="m.line_count > 1" class="muted">（连续 {{ m.line_count }} 句）</span>
            </div>
            <div v-if="!m.is_valid && m.error_reason" class="move-error">
              判负原因：{{ m.error_reason }}
            </div>
          </div>
        </div>

        <div class="panel input-panel">
          <div class="turn-hint">
            <template v-if="game.status === 'PLAYING' && isMyTurn">
              <span class="text-accent bold">轮到你作答</span>
              （须为包含令字「{{ game.keyword }}」的真实古诗词句，可提交单句或连续几句）
            </template>
            <template v-else-if="game.status === 'PLAYING'">
              等待 <b>{{ currentPlayer?.username }}</b> 作答…
            </template>
            <template v-else>
              对局已结束：{{ END_REASON_LABELS[game.end_reason] || game.end_reason }}，{{
                game.winner_id === auth.userId ? '你获胜了！' : '你落败了'
              }}
            </template>
          </div>
          <el-input
            v-model="inputText"
            size="large"
            class="poem-input"
            :disabled="!canInput"
            placeholder="例如：明月几时有，把酒问青天。"
            :maxlength="100"
            show-word-limit
            clearable
            aria-label="输入诗句"
            @keyup.enter="submitMove"
          />
          <div class="input-actions">
            <span class="muted small action-hint">
              <template v-if="!isMyTurn && game.status === 'PLAYING'">未轮到你可提交</template>
              <template v-else-if="isMyTurn && isExpired">时间已到，等待服务器判定…</template>
              <template v-else-if="isMyTurn">按 Enter 回车提交</template>
            </span>
            <div class="action-buttons">
              <el-button
                type="primary"
                size="large"
                :loading="submitting"
                :disabled="!canSubmit"
                @click="submitMove"
              >
                提交诗句
              </el-button>
              <el-button
                type="danger"
                plain
                size="large"
                :loading="resigning"
                :disabled="!isMyTurn || game.status !== 'PLAYING'"
                @click="handleResign"
              >
                放弃本局
              </el-button>
            </div>
          </div>
          <el-button
            v-if="game.status === 'FINISHED'"
            type="primary"
            plain
            class="result-link"
            @click="$router.replace(`/games/${gameId}/result`)"
          >
            查看完整对局结果
          </el-button>
        </div>
      </div>
    </template>

    <div v-else class="panel">
      <el-skeleton :rows="6" animated />
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { gameApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { connectSocket } from '@/utils/socket'
import { END_REASON_LABELS, MISTAKE_TYPE_LABELS } from '@/utils/format'
import {
  startServerClock,
  stopServerClock,
  syncServerTime,
  useCountdown,
} from '@/composables/useCountdown'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const gameId = Number(route.params.id)

const game = ref(null)
const moves = ref([])
const deadlineMs = ref(0)
const inputText = ref('')
const submitting = ref(false)
const resigning = ref(false)
const errorMsg = ref('')

const { remainingMs, remainingSeconds, isWarning, isExpired } = useCountdown(deadlineMs)

const players = computed(() => (game.value ? [game.value.player1, game.value.player2] : []))
const isMyTurn = computed(
  () => !!game.value && game.value.status === 'PLAYING' && game.value.current_player_id === auth.userId,
)
const currentPlayer = computed(() => {
  if (!game.value) return null
  return game.value.current_player_id === game.value.player1?.id ? game.value.player1 : game.value.player2
})
const canInput = computed(() => isMyTurn.value && game.value?.status === 'PLAYING' && !submitting.value)
const canSubmit = computed(() => canInput.value && !isExpired.value && remainingSeconds.value > 0)
const progressPercent = computed(() => {
  if (!game.value) return 0
  const total = (game.value.timeout_seconds || 60) * 1000
  return Math.min(100, Math.max(0, Math.round((remainingMs.value / total) * 100)))
})
const ringColor = computed(() => (isWarning.value ? '#a23b2a' : '#b08d57'))

let socket = null
const handlers = {}
let redirectTimer = null
let finishedNavDone = false

function genRequestId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID()
  return `req-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`
}

function applyGame(data, { redirectIfFinished = true } = {}) {
  if (!data) return
  game.value = data
  moves.value = Array.isArray(data.moves) ? [...data.moves] : []
  deadlineMs.value = data.turn_deadline_ms || 0
  syncServerTime(data.server_time_ms)
  if (data.status === 'FINISHED' && redirectIfFinished) {
    scheduleResultRedirect(data.finished_at)
  }
}

function scheduleResultRedirect(immediate = false) {
  if (finishedNavDone) return
  finishedNavDone = true
  const delay = immediate ? 0 : 1500
  redirectTimer = setTimeout(() => {
    router.replace(`/games/${gameId}/result`)
  }, delay)
}

function upsertMove(move) {
  if (!move || move.id == null) return
  if (!moves.value.some((m) => m.id === move.id)) {
    moves.value.push(move)
  }
}

function onPoemSubmitted(payload) {
  if (!payload || payload.game_id !== gameId || !game.value) return
  upsertMove(payload.move)
  game.value.current_player_id = payload.current_player_id
  game.value.turn_number = payload.turn_number
  deadlineMs.value = payload.turn_deadline_ms
  syncServerTime(payload.server_time_ms)
}

function onTurnChanged(payload) {
  if (!payload || payload.game_id !== gameId || !game.value || game.value.status !== 'PLAYING') return
  game.value.current_player_id = payload.current_player_id
  game.value.turn_number = payload.turn_number
  deadlineMs.value = payload.turn_deadline_ms
  syncServerTime(payload.server_time_ms)
}

function onCountdownUpdate(payload) {
  if (!payload || payload.game_id !== gameId || !game.value || game.value.status !== 'PLAYING') return
  if (payload.current_player_id) game.value.current_player_id = payload.current_player_id
  if (payload.turn_number) game.value.turn_number = payload.turn_number
  deadlineMs.value = payload.turn_deadline_ms
  syncServerTime(payload.server_time_ms)
}

function onPoemRejected(payload) {
  if (!payload || payload.game_id !== gameId) return
  if (payload.player_id === auth.userId) {
    ElMessage.error(`提交无效：${payload.error_reason || '请重新查看对局结果'}`)
  }
}

function onGameEnded(payload) {
  if (payload && payload.game && payload.game.id === gameId) {
    applyGame(payload.game)
  }
}

function onStateSync(payload) {
  if (!payload) return
  syncServerTime(payload.server_time_ms)
  const detail = (payload.games || []).find((g) => g.id === gameId)
  if (detail) {
    applyGame(detail)
  }
}

function setupSocket() {
  if (!auth.token) return
  socket = connectSocket(auth.token)
  handlers.poem_submitted = onPoemSubmitted
  handlers.turn_changed = onTurnChanged
  handlers.countdown_update = onCountdownUpdate
  handlers.poem_rejected = onPoemRejected
  handlers.game_timeout = onGameEnded
  handlers.player_resigned = onGameEnded
  handlers.game_finished = onGameEnded
  handlers.state_sync = onStateSync
  for (const [evt, fn] of Object.entries(handlers)) socket.on(evt, fn)
}

function teardownSocket() {
  if (socket) {
    for (const [evt, fn] of Object.entries(handlers)) socket.off(evt, fn)
  }
  socket = null
}

async function loadGame() {
  try {
    const data = await gameApi.detail(gameId)
    finishedNavDone = false
    applyGame(data)
  } catch (e) {
    errorMsg.value = e.message || '加载对局失败'
  }
}

async function submitMove() {
  if (!game.value || game.value.status !== 'PLAYING') return
  if (!isMyTurn.value) {
    ElMessage.warning('还未轮到你行动')
    return
  }
  const content = inputText.value.trim()
  if (!content) {
    ElMessage.warning('请输入包含令字的诗句')
    return
  }
  submitting.value = true
  try {
    const data = await gameApi.submit(gameId, { content, request_id: genRequestId() })
    if (data.valid) {
      upsertMove(data.move)
      game.value.current_player_id = data.game.current_player_id
      game.value.turn_number = data.game.turn_number
      deadlineMs.value = data.game.turn_deadline_ms
      syncServerTime(data.game.server_time_ms)
      inputText.value = ''
      ElMessage.success('回答有效，轮到对手了')
    } else {
      ElMessage.error(`提交无效：${data.error_reason}`)
      applyGame(data.game)
    }
  } catch (e) {
    if (e.code === 3003) {
      ElMessage.warning('对局已结束')
      await loadGame()
    } else if (e.code === 3004) {
      ElMessage.warning('还未轮到你行动')
      await loadGame()
    } else {
      ElMessage.error(e.message || '提交失败')
    }
  } finally {
    submitting.value = false
  }
}

async function handleResign() {
  try {
    await ElMessageBox.confirm(
      '确定要放弃本局游戏吗？放弃后将立即判负，对手获胜，且无法撤销。',
      '放弃本局',
      { confirmButtonText: '确定放弃', cancelButtonText: '取消', type: 'warning' },
    )
  } catch (e) {
    return
  }
  resigning.value = true
  try {
    const data = await gameApi.resign(gameId, { request_id: genRequestId() })
    applyGame(data.game)
  } catch (e) {
    if (e.code === 3003) {
      ElMessage.warning('对局已结束')
      await loadGame()
    } else if (e.code === 3004) {
      ElMessage.warning('还未轮到你行动，无法放弃')
    } else {
      ElMessage.error(e.message || '放弃失败')
    }
  } finally {
    resigning.value = false
  }
}

onMounted(async () => {
  startServerClock()
  await loadGame()
  if (!errorMsg.value) setupSocket()
})

onBeforeUnmount(() => {
  teardownSocket()
  if (redirectTimer) clearTimeout(redirectTimer)
  stopServerClock()
})
</script>

<style scoped>
.battle-page {
  max-width: 1080px;
}

.battle-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.room-name {
  font-size: 20px;
  font-weight: 700;
  letter-spacing: 0.06em;
  margin-bottom: 4px;
}

.top-keyword {
  display: flex;
  align-items: center;
  gap: 12px;
}

.keyword-label {
  font-size: 13px;
  letter-spacing: 0.08em;
}

.top-countdown {
  display: flex;
  align-items: center;
}

.ring-inner {
  display: flex;
  align-items: baseline;
  gap: 2px;
}

.ring-num {
  font-size: 24px;
  font-weight: 700;
  color: var(--ink);
}

.ring-num.warning {
  color: var(--accent);
}

.ring-unit {
  font-size: 12px;
  color: var(--ink-soft);
}

.players-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin-bottom: 14px;
}

.player-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 18px;
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}

.player-card.me {
  background: #fbf7ea;
}

.player-card.active {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px rgba(162, 59, 42, 0.18);
}

.player-card.winner {
  border-color: #67c23a;
}

.player-card.loser {
  opacity: 0.75;
}

.player-name {
  font-weight: 700;
  font-family: var(--serif);
  letter-spacing: 0.05em;
  display: flex;
  align-items: center;
  gap: 6px;
}

.battle-main {
  display: grid;
  grid-template-columns: 1.25fr 1fr;
  gap: 14px;
  align-items: start;
}

@media (max-width: 900px) {
  .battle-main {
    grid-template-columns: 1fr;
  }
}

.moves-panel {
  max-height: 560px;
  overflow-y: auto;
}

.move-item {
  border: 1px solid var(--line);
  border-left: 4px solid var(--gold);
  border-radius: 8px;
  padding: 12px 14px;
  margin-bottom: 10px;
  background: #fffef9;
}

.move-item.mine {
  background: #fcf8ee;
}

.move-item.invalid {
  border-left-color: var(--accent);
  background: #fdf3f0;
}

.move-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.move-player {
  font-weight: 600;
  font-size: 14px;
}

.move-turn {
  font-size: 12px;
}

.move-text {
  font-size: 19px;
  line-height: 1.6;
  margin-bottom: 4px;
}

.move-meta {
  font-size: 13px;
  color: var(--ink-soft);
}

.move-error {
  margin-top: 4px;
  color: var(--accent);
  font-size: 13px;
}

.turn-hint {
  font-size: 14px;
  line-height: 1.7;
  margin-bottom: 12px;
  min-height: 24px;
}

.poem-input {
  margin-bottom: 12px;
}

.poem-input :deep(.el-input__inner) {
  font-family: var(--serif);
  font-size: 18px;
  letter-spacing: 0.04em;
}

.input-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.action-hint {
  min-height: 18px;
}

.action-buttons {
  display: flex;
  gap: 8px;
}

.result-link {
  margin-top: 14px;
  width: 100%;
}
</style>
