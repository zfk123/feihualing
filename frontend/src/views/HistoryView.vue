<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">游戏记录</h2>
        <p class="page-subtitle">你的历史对局，点击可查看完整对战记录</p>
      </div>
      <el-button :icon="Refresh" @click="load">刷新</el-button>
    </div>

    <div class="panel">
      <el-table v-loading="loading" :data="items" empty-text="还没有对局记录，去大厅来一局吧">
        <el-table-column prop="id" label="对局" width="80" />
        <el-table-column label="房间" min-width="140">
          <template #default="{ row }">{{ row.room_name || '-' }}</template>
        </el-table-column>
        <el-table-column label="对手" min-width="110">
          <template #default="{ row }">
            {{ row.opponent?.username || '-' }}
            <el-tag v-if="row.opponent?.is_bot" size="small" type="info">机器人</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="令字" width="80">
          <template #default="{ row }"><span class="keyword-seal mini-seal poem-text">{{ row.keyword }}</span></template>
        </el-table-column>
        <el-table-column label="结果" width="100">
          <template #default="{ row }">
            <el-tag v-if="row.my_result === 'WIN'" type="success">胜</el-tag>
            <el-tag v-else-if="row.my_result === 'LOSE'" type="danger">负</el-tag>
            <el-tag v-else type="warning">进行中</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="结束原因" width="120">
          <template #default="{ row }">
            {{ row.end_reason ? (END_REASON_LABELS[row.end_reason] || row.end_reason) : '-' }}
          </template>
        </el-table-column>
        <el-table-column label="开始时间" width="165">
          <template #default="{ row }">{{ formatTime(row.started_at) }}</template>
        </el-table-column>
        <el-table-column label="结束时间" width="165">
          <template #default="{ row }">{{ formatTime(row.finished_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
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
    ElMessage.error(e.message || '获取游戏记录失败')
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
  width: 26px;
  height: 26px;
  font-size: 14px;
  border-radius: 5px;
}
</style>
