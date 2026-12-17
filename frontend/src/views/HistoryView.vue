<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">游戏记录</h2>
        <p class="page-subtitle">全部历史对局</p>
      </div>
      <el-button :icon="Refresh" @click="load">刷新</el-button>
    </div>

    <div class="panel">
      <el-table v-loading="loading" :data="items">
        <template #empty>
          <el-empty description="暂无对局记录" :image-size="76">
            <el-button type="primary" plain @click="$router.push('/lobby')">去大厅</el-button>
          </el-empty>
        </template>
        <el-table-column label="对局" width="68">
          <template #default="{ row }">
            <span class="game-id muted">#{{ row.id }}</span>
          </template>
        </el-table-column>
        <el-table-column label="房间" min-width="140">
          <template #default="{ row }">
            <span class="poem-text room-cell">{{ row.room_name || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="对手" min-width="125">
          <template #default="{ row }">
            <span class="opponent-cell">
              <UserAvatar :user="row.opponent" :size="24" />
              <span>{{ row.opponent?.username || '-' }}</span>
              <el-tag v-if="row.opponent?.is_bot" size="small" type="info" effect="plain">机器人</el-tag>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="令字" width="72">
          <template #default="{ row }"><span class="keyword-seal mini-seal poem-text">{{ row.keyword }}</span></template>
        </el-table-column>
        <el-table-column label="结果" width="82">
          <template #default="{ row }">
            <el-tag v-if="row.my_result === 'WIN'" type="success" effect="plain">胜</el-tag>
            <el-tag v-else-if="row.my_result === 'LOSE'" type="danger" effect="plain">负</el-tag>
            <el-tag v-else type="warning" effect="plain">进行中</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="结束原因" min-width="92">
          <template #default="{ row }">
            {{ row.end_reason ? (END_REASON_LABELS[row.end_reason] || row.end_reason) : '-' }}
          </template>
        </el-table-column>
        <el-table-column label="开始时间" width="164">
          <template #default="{ row }">{{ formatTime(row.started_at) }}</template>
        </el-table-column>
        <el-table-column label="结束时间" width="164">
          <template #default="{ row }">{{ formatTime(row.finished_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="98" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="viewGame(row)">
              {{ row.status === 'PLAYING' ? '进入对局' : '查看记录' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pager">
        <el-pagination
          layout="total, prev, pager, next"
          :total="total"
          :page-size="pageSize"
          :current-page="page"
          @current-change="onPageChange"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { gameApi } from '@/api'
import UserAvatar from '@/components/UserAvatar.vue'
import { END_REASON_LABELS, formatTime } from '@/utils/format'

const router = useRouter()
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const loading = ref(false)

async function load() {
  loading.value = true
  try {
    const data = await gameApi.list({ page: page.value, page_size: pageSize })
    items.value = data.items
    total.value = data.total
  } catch (e) {
    ElMessage.error(e.message || '游戏记录加载失败')
  } finally {
    loading.value = false
  }
}

function onPageChange(p) {
  page.value = p
  load()
}

function viewGame(row) {
  if (row.status === 'PLAYING') {
    router.push(`/games/${row.id}`)
  } else {
    router.push(`/games/${row.id}/result`)
  }
}

onMounted(load)
</script>

<style scoped>
.mini-seal {
  width: 28px;
  height: 28px;
  font-size: 15px;
  border-radius: 6px;
}

.game-id {
  font-variant-numeric: tabular-nums;
}

.room-cell {
  font-weight: 600;
  letter-spacing: 0.04em;
}

.opponent-cell {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
}

.mini-avatar {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--gold-wash);
  border: 1px solid rgba(150, 117, 59, 0.25);
  color: var(--gold);
  font-family: var(--serif);
  font-size: 12px;
  font-weight: 700;
  flex-shrink: 0;
}

:deep(.el-table__empty-block) {
  min-height: 220px;
}
</style>
