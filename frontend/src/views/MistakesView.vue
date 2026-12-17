<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">错题本</h2>
        <p class="page-subtitle">自动记录错误提交，温故知新</p>
      </div>
      <div class="head-actions">
        <el-button
          type="danger"
          plain
          :icon="Delete"
          :loading="clearing"
          :disabled="loading"
          @click="clearAll"
        >
          清空错题本
        </el-button>
      </div>
    </div>

    <div class="panel">
      <div class="filter-bar">
        <el-input
          v-model="filters.keyword"
          placeholder="按令字筛选"
          maxlength="1"
          clearable
          style="width: 190px"
          @change="reload"
        />
        <el-select v-model="filters.error_type" placeholder="全部错误类型" clearable style="width: 170px" @change="reload">
          <el-option label="诗句不存在" value="POEM_NOT_FOUND" />
          <el-option label="不含令字" value="KEYWORD_MISSING" />
          <el-option label="重复诗句" value="DUPLICATE" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="reload">查询</el-button>
        <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
      </div>

      <el-table v-loading="loading" :data="items">
        <template #empty>
          <el-empty description="暂无错题记录" :image-size="72">
            <el-button type="primary" plain @click="$router.push('/lobby')">去大厅</el-button>
          </el-empty>
        </template>
        <el-table-column label="错误输入" min-width="180">
          <template #default="{ row }">
            <span class="poem-text mistake-input">{{ row.original_input }}</span>
          </template>
        </el-table-column>
        <el-table-column label="令字" width="80">
          <template #default="{ row }"><span class="keyword-seal mini-seal poem-text">{{ row.keyword }}</span></template>
        </el-table-column>
        <el-table-column label="错误类型" width="110">
          <template #default="{ row }">
            <el-tag :type="typeTag(row.error_type)" size="small" effect="plain">{{ MISTAKE_TYPE_LABELS[row.error_type] || row.error_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="error_reason" label="错误原因" min-width="190" />
        <el-table-column label="关联诗句" min-width="150">
          <template #default="{ row }">
            <template v-if="row.poem">{{ row.poem.author }}《{{ row.poem.title }}》</template>
            <span v-else class="muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="提交时间" width="165">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="openDetail(row)">详情</el-button>
            <el-button size="small" type="danger" plain @click="remove(row)">删除</el-button>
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

    <el-drawer v-model="detailVisible" title="错题详情" size="min(460px, 100vw)">
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="本局令字">{{ detail.keyword }}</el-descriptions-item>
          <el-descriptions-item label="原始输入">
            <span class="poem-text">{{ detail.original_input }}</span>
          </el-descriptions-item>
          <el-descriptions-item v-if="detail.normalized_input !== detail.original_input" label="规范化输入">
            <span class="poem-text">{{ detail.normalized_input }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="错误类型">
            <el-tag :type="typeTag(detail.error_type)" size="small">
              {{ MISTAKE_TYPE_LABELS[detail.error_type] || detail.error_type }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="错误原因">{{ detail.error_reason }}</el-descriptions-item>
          <el-descriptions-item label="关联诗句">
            <template v-if="detail.poem">
              {{ detail.poem.author }}《{{ detail.poem.title }}》
              <span v-if="detail.poem.dynasty" class="muted">（{{ detail.poem.dynasty }}）</span>
              <div v-if="detail.poem_line_text" class="poem-text line-text">{{ detail.poem_line_text }}</div>
            </template>
            <span v-else class="muted">无关联诗句</span>
          </el-descriptions-item>
          <el-descriptions-item label="提交时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
        </el-descriptions>
        <div class="drawer-footer">
          <el-button type="danger" plain @click="remove(detail)">删除此错题</el-button>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Refresh, Search } from '@element-plus/icons-vue'
import { mistakeApi } from '@/api'
import { MISTAKE_TYPE_LABELS, formatTime } from '@/utils/format'

const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const loading = ref(false)
const filters = reactive({ keyword: '', error_type: '' })
const detailVisible = ref(false)
const detail = ref(null)
const clearing = ref(false)

function typeTag(type) {
  return type === 'POEM_NOT_FOUND' ? 'danger' : type === 'KEYWORD_MISSING' ? 'warning' : 'info'
}

async function load() {
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize }
    const keyword = (filters.keyword || '').trim()
    if (keyword) params.keyword = keyword
    if (filters.error_type) params.error_type = filters.error_type
    const data = await mistakeApi.list(params)
    items.value = data.items
    total.value = data.total
  } catch (e) {
    ElMessage.error(e.message || '错题列表加载失败')
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  load()
}

function resetFilters() {
  filters.keyword = ''
  filters.error_type = ''
  reload()
}

function onPageChange(p) {
  page.value = p
  load()
}

async function openDetail(row) {
  try {
    detail.value = await mistakeApi.detail(row.id)
    detailVisible.value = true
  } catch (e) {
    ElMessage.error(e.message || '加载详情失败')
  }
}

async function remove(row) {
  try {
    await ElMessageBox.confirm('确定删除这条错题？删除后不可恢复。', '删除错题', {
      confirmButtonText: '确定删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch (e) {
    return
  }
  try {
    await mistakeApi.remove(row.id)
    ElMessage.success('已删除')
    detailVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  }
}

async function clearAll() {
  try {
    await ElMessageBox.confirm('确定清空全部错题？此操作不可恢复。', '清空错题本', {
      confirmButtonText: '确定清空',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch (e) {
    return
  }
  clearing.value = true
  try {
    const data = await mistakeApi.clear()
    const deleted = data?.deleted ?? 0
    ElMessage.success(deleted > 0 ? `已清空 ${deleted} 条错题` : '错题本已为空')
    filters.keyword = ''
    filters.error_type = ''
    detailVisible.value = false
    page.value = 1
    await load()
  } catch (e) {
    ElMessage.error(e.message || '清空失败')
  } finally {
    clearing.value = false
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

.mistake-input {
  font-size: 15px;
  font-weight: 600;
  color: var(--ink);
}

.line-text {
  margin-top: 6px;
  font-size: 16px;
  color: var(--ink);
}

.drawer-footer {
  margin-top: 20px;
  padding-top: 14px;
  border-top: 1px dashed var(--line);
}

:deep(.el-table__empty-block) {
  min-height: 220px;
}

:deep(.el-drawer__body) {
  padding: 16px 20px 22px;
}

.head-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
</style>
