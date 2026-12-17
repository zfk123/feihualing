<template>
  <div class="page result-page">
    <div v-if="errorMsg" class="panel">
      <el-result icon="warning" title="无法查看对局" :sub-title="errorMsg">
        <template #extra>
          <el-button type="primary" @click="$router.push('/lobby')">返回大厅</el-button>
        </template>
      </el-result>
    </div>

    <template v-else-if="game">
      <div class="result-banner panel" :class="iWon ? 'win' : 'lose'">
        <div class="banner-seal poem-text">{{ iWon ? '胜' : '负' }}</div>
        <div class="banner-text">
          <h2 class="banner-title poem-text">{{ iWon ? '恭喜获胜！' : '惜败一局' }}</h2>
          <p class="banner-sub">
            结束原因：{{ END_REASON_LABELS[game.end_reason] || game.end_reason }} ·
            本局令字「{{ game.keyword }}」
          </p>
        </div>
        <div class="banner-actions">
          <el-button type="primary" @click="$router.push('/lobby')">返回大厅</el-button>
          <el-button @click="$router.push('/history')">查看游戏记录</el-button>
          <el-button @click="$router.push('/rooms/create')">再来一局</el-button>
        </div>
      </div>

      <div class="meta-grid">
        <div class="meta-card panel">
          <div class="meta-label">本局令字</div>
          <div class="keyword-seal small-seal poem-text">{{ game.keyword }}</div>
        </div>
        <div class="meta-card panel">
          <div class="meta-label">对局用时</div>
          <div class="meta-value">{{ formatDuration(game.duration_seconds) }}</div>
        </div>
        <div class="meta-card panel">
          <div class="meta-label">开始时间</div>
          <div class="meta-value small-val">{{ formatTime(game.started_at) }}</div>
        </div>
        <div class="meta-card panel">
          <div class="meta-label">结束时间</div>
          <div class="meta-value small-val">{{ formatTime(game.finished_at) }}</div>
        </div>
      </div>

      <div class="panel players-panel">
        <h3 class="section-title">对局双方</h3>
        <div class="players-row">
          <div class="player-line" :class="{ winner: game.winner_id === game.player1?.id }">
            <UserAvatar :user="game.player1" :size="28" />
            <span class="p-name">
              {{ game.player1?.username }}
              <el-tag v-if="game.player1?.is_bot" size="small" type="info">机器人</el-tag>
              <el-tag v-if="game.player1?.id === auth.userId" size="small">我</el-tag>
            </span>
            <el-tag :type="game.winner_id === game.player1?.id ? 'success' : 'danger'">
              {{ game.winner_id === game.player1?.id ? '胜' : '负' }}
            </el-tag>
          </div>
          <div class="vs poem-text">对</div>
          <div class="player-line" :class="{ winner: game.winner_id === game.player2?.id }">
            <UserAvatar :user="game.player2" :size="28" />
            <span class="p-name">
              {{ game.player2?.username }}
              <el-tag v-if="game.player2?.is_bot" size="small" type="info">机器人</el-tag>
              <el-tag v-if="game.player2?.id === auth.userId" size="small">我</el-tag>
            </span>
            <el-tag :type="game.winner_id === game.player2?.id ? 'success' : 'danger'">
              {{ game.winner_id === game.player2?.id ? '胜' : '负' }}
            </el-tag>
          </div>
        </div>
      </div>

      <div class="panel">
        <h3 class="section-title">完整对战记录</h3>
        <el-empty v-if="!game.moves.length" description="暂无提交记录" :image-size="70" />
        <el-table v-else :data="game.moves" size="small">
          <el-table-column prop="turn_number" label="回合" width="70" />
          <el-table-column label="玩家" width="150">
            <template #default="{ row }">
              <span class="player-cell">
                <UserAvatar :user="row.player" :size="22" />
                <span>{{ row.player?.username }}</span>
                <el-tag v-if="row.player?.is_bot" size="small" type="info">机器人</el-tag>
              </span>
            </template>
          </el-table-column>
          <el-table-column label="提交内容" min-width="230">
            <template #default="{ row }">
              <span class="poem-text move-text">{{ row.submitted_text }}</span>
              <div v-if="row.poem" class="muted small">
                —— {{ row.poem.author }}《{{ row.poem.title }}》
                <span v-if="row.poem.dynasty"> · {{ row.poem.dynasty }}</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="判定" width="200">
            <template #default="{ row }">
              <el-tag :type="row.is_valid ? 'success' : 'danger'" size="small">
                {{ row.is_valid ? '有效' : (MISTAKE_TYPE_LABELS[row.error_type] || '无效') }}
              </el-tag>
              <div v-if="!row.is_valid && row.error_reason" class="muted small">
                {{ row.error_reason }}
              </div>
            </template>
          </el-table-column>
          <el-table-column label="提交时间" width="165">
            <template #default="{ row }">{{ formatTime(row.submitted_at) }}</template>
          </el-table-column>
        </el-table>
      </div>
    </template>

    <div v-else class="panel">
      <el-skeleton :rows="6" animated />
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { gameApi } from '@/api'
import UserAvatar from '@/components/UserAvatar.vue'
import { useAuthStore } from '@/stores/auth'
import {
  END_REASON_LABELS,
  MISTAKE_TYPE_LABELS,
  formatDuration,
  formatTime,
} from '@/utils/format'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const gameId = Number(route.params.id)
const game = ref(null)
const errorMsg = ref('')

const iWon = computed(() => !!game.value && game.value.winner_id === auth.userId)

onMounted(async () => {
  try {
    const data = await gameApi.detail(gameId)
    if (data.status === 'PLAYING') {
      router.replace(`/games/${gameId}`)
      return
    }
    game.value = data
  } catch (e) {
    errorMsg.value = e.message || '加载对局失败'
  }
})
</script>

<style scoped>
.result-page {
  max-width: 1060px;
}

.result-banner {
  position: relative;
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
  margin-bottom: 16px;
  border-left: 6px solid var(--gold);
  overflow: hidden;
}

.result-banner.win {
  border-left-color: var(--jade);
  background:
    radial-gradient(circle at 92% 10%, rgba(63, 122, 69, 0.1), transparent 42%),
    linear-gradient(140deg, #fffdf7, #f5faf2);
}

.result-banner.lose {
  border-left-color: var(--accent);
  background:
    radial-gradient(circle at 92% 10%, rgba(159, 58, 43, 0.08), transparent 42%),
    linear-gradient(140deg, #fffdf7, #fbf2ee);
}

.banner-seal {
  width: 66px;
  height: 66px;
  border-radius: 14px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 35px;
  font-weight: 700;
  color: #fff;
  flex-shrink: 0;
  box-shadow: 0 5px 14px rgba(60, 40, 20, 0.18);
}

.result-banner.win .banner-seal {
  background: linear-gradient(155deg, #5e9a64, var(--jade));
}

.result-banner.lose .banner-seal {
  background: linear-gradient(155deg, #bf5842, var(--accent));
}

.banner-text {
  flex: 1;
  min-width: 200px;
}

.banner-title {
  margin: 0 0 6px;
  font-size: clamp(22px, 2.6vw, 27px);
  letter-spacing: 0.1em;
  color: var(--ink);
}

.banner-sub {
  margin: 0;
  color: var(--ink-soft);
  font-size: 14px;
  line-height: 1.7;
}

.banner-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}

.meta-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: flex-start;
  border-radius: var(--radius-md);
  padding: 16px 18px;
}

.meta-label {
  font-size: 12px;
  color: var(--ink-soft);
  letter-spacing: 0.1em;
}

.meta-value {
  font-size: 20px;
  font-weight: 700;
  color: var(--ink);
}

.meta-value.small-val {
  font-size: 14px;
  font-weight: 500;
}

.small-seal {
  width: 42px;
  height: 42px;
  font-size: 23px;
  border-radius: 9px;
}

.players-panel {
  margin-bottom: 16px;
}

.players-row {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}

.player-line {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  min-width: 190px;
  justify-content: space-between;
  background: var(--card-soft);
}

.player-line.winner {
  border-color: rgba(63, 122, 69, 0.5);
  background: var(--jade-wash);
}

.p-name {
  font-weight: 600;
  font-family: var(--serif);
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.player-cell {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.vs {
  font-size: 18px;
  color: var(--gold);
  font-family: var(--serif);
}

.move-text {
  font-size: 15px;
}

@media (max-width: 640px) {
  .meta-grid {
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }

  .meta-card {
    padding: 12px 14px;
  }

  .banner-actions {
    width: 100%;
  }

  .banner-actions .el-button {
    flex: 1;
    margin-left: 0;
  }

  .player-line {
    flex: 1;
    min-width: 150px;
  }
}
</style>
