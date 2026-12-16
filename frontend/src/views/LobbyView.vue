<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">游戏大厅</h2>
        <p class="page-subtitle">选择一个等待中的房间加入，或创建自己的房间邀请好友对战</p>
      </div>
      <div class="head-actions">
        <el-select v-model="filters.status" placeholder="全部状态" clearable style="width: 130px" @change="reload">
          <el-option label="等待中" value="WAITING" />
          <el-option label="进行中" value="PLAYING" />
          <el-option label="已结束" value="FINISHED" />
          <el-option label="已关闭" value="CLOSED" />
        </el-select>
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
            <el-button v-else-if="row.status === 'WAITING'" size="small" @click="enterRoom(row)">
              进入
            </el-button>
            <span v-else class="muted small">不可加入</span>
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
import { onMounted, reactive, ref } from 'vue'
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
const filters = reactive({ status: '' })

async function load() {
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize }
    if (filters.status) params.status = filters.status
    const data = await roomApi.list(params)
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
