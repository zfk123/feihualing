<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">游戏大厅</h2>
        <p class="page-subtitle">仅展示等待玩家加入的房间（1/2 人）；对局结束或解散的房间会自动移除</p>
      </div>
      <div class="head-actions">
        <el-button :icon="Refresh" @click="reload">刷新</el-button>
        <el-button type="primary" @click="$router.push('/rooms/create')">创建房间</el-button>
      </div>
    </div>

    <div class="panel">
      <el-table v-loading="loading" :data="rooms" empty-text="暂无房间，点击右上角创建一间吧">
        <el-table-column prop="room_name" label="房间名称" min-width="170" />
        <el-table-column label="房主" min-width="110">
          <template #default="{ row }">{{ row.host?.username || '-' }}</template>
        </el-table-column>
        <el-table-column label="人数" width="80">
          <template #default="{ row }">{{ row.player_count }}/{{ row.max_players }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="ROOM_STATUS_TAG_TYPES[row.status] || 'info'">
              {{ ROOM_STATUS_LABELS[row.status] || row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="令字模式" width="100">
          <template #default="{ row }">{{ row.keyword_mode === 'CUSTOM' ? '自定义' : '随机' }}</template>
        </el-table-column>
        <el-table-column label="回合时限" width="100">
          <template #default="{ row }">{{ row.timeout_seconds }} 秒</template>
        </el-table-column>
        <el-table-column label="创建时间" min-width="165">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.can_join"
              type="primary"
              size="small"
              :loading="joiningId === row.id"
              @click="join(row)"
            >
              加入
            </el-button>
            <el-button v-else size="small" @click="enterRoom(row)">
              进入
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
import { roomApi } from '@/api'
import {
  ROOM_STATUS_LABELS,
  ROOM_STATUS_TAG_TYPES,
  formatTime,
} from '@/utils/format'

const router = useRouter()
const rooms = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const loading = ref(false)
const joiningId = ref(null)

async function load() {
  loading.value = true
  try {
    const data = await roomApi.list({ page: page.value, page_size: pageSize })
    rooms.value = data.items
    total.value = data.total
  } catch (e) {
    ElMessage.error(e.message || '获取房间列表失败')
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  load()
}

function onPageChange(p) {
  page.value = p
  load()
}

async function join(row) {
  joiningId.value = row.id
  try {
    await roomApi.join(row.id)
    router.push(`/rooms/${row.id}`)
  } catch (e) {
    ElMessage.error(e.message || '加入房间失败')
    load()
  } finally {
    joiningId.value = null
  }
}

function enterRoom(row) {
  router.push(`/rooms/${row.id}`)
}

onMounted(load)
</script>

<style scoped>
.head-actions {
  display: flex;
  gap: 10px;
  align-items: center;
}
</style>
