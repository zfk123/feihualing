<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">错题本</h2>
        <p class="page-subtitle">每一次错误提交都会自动记录在这里，温故而知新</p>
      </div>
    </div>

    <div class="panel">
      <div class="filter-bar">
        <el-input
          v-model="filters.keyword"
          placeholder="按令字筛选（单个汉字）"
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

      <el-table v-loading="loading" :data="items" empty-text="暂无错题记录">
        <el-table-column prop="original_input" label="错误输入" min-width="180" />
        <el-table-column label="令字" width="80">
          <template #default="{ row }"><span class="keyword-seal mini-seal poem-text">{{ row.keyword }}</span></template>
        </el-table-column>
        <el-table-column label="错误类型" width="110">
          <template #default="{ row }">
            <el-tag :type="typeTag(row.error_type)" size="small">{{ MISTAKE_TYPE_LABELS[row.error_type] || row.error_type }}</el-tag>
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

    <el-drawer v-model="detailVisible" title="错题详情" size="460px">
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="记录 ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="对局 ID">{{ detail.game_id }}</el-descriptions-item>
          <el-descriptions-item label="本局令字">{{ detail.keyword }}</el-descriptions-item>
          <el-descriptions-item label="原始输入">
            <span class="poem-text">{{ detail.original_input }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="规范化输入">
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
            <span v-else class="muted">未匹配到诗句</span>
          </el-descriptions-item>
          <el-descriptions-item label="提交时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
        </el-descriptions>
        <div class="drawer-footer">
          <el-button type="danger" plain @click="remove(detail)">删除这条错题</el-button>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Search } from '@element-plus/icons-vue'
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
    ElMessage.error(e.message || '获取错题列表失败')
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
    await ElMessageBox.confirm('确定要删除这条错题记录吗？删除后不可恢复。', '删除错题', {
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

onMounted(load)
</script>

<style scoped>
.mini-seal {
  width: 26px;
  height: 26px;
  font-size: 14px;
  border-radius: 5px;
}

.line-text {
  margin-top: 6px;
  font-size: 16px;
}

.drawer-footer {
  margin-top: 18px;
}
</style>
