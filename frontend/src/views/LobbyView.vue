<template>
  <div class="page lobby-page">
    <div class="page-head">
      <div>
        <h2 class="page-title">游戏大厅</h2>
        <p class="page-subtitle">仅显示等待玩家加入的房间（1/2 人）</p>
      </div>
      <div class="head-actions">
        <el-button :icon="Refresh" :loading="loading" @click="reload">刷新</el-button>
        <el-button type="primary" :icon="Plus" @click="$router.push('/rooms/create')">创建房间</el-button>
      </div>
    </div>

    <div class="panel lobby-panel">
      <div class="lobby-meta">
        <span class="meta-dot" aria-hidden="true"></span>
        <span class="muted small">共 <b class="text-accent">{{ total }}</b> 间等待中的房间</span>
      </div>

      <el-table v-loading="loading" :data="rooms">
        <template #empty>
          <el-empty description="暂无等待中的房间" :image-size="76">
            <el-button type="primary" :icon="Plus" @click="$router.push('/rooms/create')">创建房间</el-button>
          </el-empty>
        </template>
        <el-table-column prop="room_name" label="房间名称" min-width="170">
          <template #default="{ row }">
            <span class="room-name poem-text">{{ row.room_name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="房主" min-width="130">
          <template #default="{ row }">
            <span class="host-cell">
              <UserAvatar :user="row.host" :size="24" />
              <span>{{ row.host?.username || '-' }}</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="人数" width="86">
          <template #default="{ row }">
            <span class="player-count"><b>{{ row.player_count }}</b>/{{ row.max_players }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="ROOM_STATUS_TAG_TYPES[row.status] || 'info'" effect="plain">
              {{ ROOM_STATUS_LABELS[row.status] || row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="令字模式" width="100">
          <template #default="{ row }">
            <span class="mode-text">{{ row.keyword_mode === 'CUSTOM' ? '自定义' : '随机' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="回合时限" width="100">
          <template #default="{ row }">{{ row.timeout_seconds }} 秒</template>
        </el-table-column>
        <el-table-column label="创建时间" min-width="165">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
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
      <div v-if="total > pageSize" class="pager">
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
import { Plus, Refresh } from '@element-plus/icons-vue'
import { roomApi } from '@/api'
import UserAvatar from '@/components/UserAvatar.vue'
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
    ElMessage.error(e.message || '房间列表加载失败')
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
.lobby-panel {
  padding-top: 16px;
}

.lobby-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.meta-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--jade);
  box-shadow: 0 0 0 3px rgba(63, 122, 69, 0.15);
}

.room-name {
  font-weight: 700;
  font-size: 15px;
  letter-spacing: 0.04em;
}

.host-cell {
  display: inline-flex;
  align-items: center;
  gap: 8px;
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

.player-count {
  color: var(--ink-soft);
}

.player-count b {
  color: var(--ink);
}

.mode-text {
  color: var(--ink-soft);
}

.head-actions {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}

.lobby-panel :deep(.el-table__empty-block) {
  min-height: 220px;
}
</style>
