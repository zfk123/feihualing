<template>
  <div class="page poem-library-page">
    <div class="page-head">
      <div>
        <h2 class="page-title">诗词库</h2>
        <p class="page-subtitle">百余万首古诗词，支持多条件检索与用户投稿</p>
      </div>
      <div class="head-actions">
        <el-button type="primary" :icon="DocumentAdd" @click="$router.push('/poems/mine')">添加诗词</el-button>
      </div>
    </div>

    <div class="panel library-panel">
      <el-tabs v-model="activeTab">
        <!-- 作品检索 -->
        <el-tab-pane label="作品检索" name="poems">
          <div class="filter-bar">
            <el-input v-model="filters.title" placeholder="作品名称" clearable class="f-title" @keyup.enter="searchPoems(1)" />
            <el-input v-model="filters.author" placeholder="作者" clearable class="f-author" @keyup.enter="searchPoems(1)" />
            <el-select v-model="filters.dynasty" placeholder="朝代" clearable class="f-dynasty" @change="searchPoems(1)">
              <el-option v-for="d in dynasties" :key="d" :label="d" :value="d" />
            </el-select>
            <el-input v-model="filters.keyword" placeholder="令字（单字）" maxlength="1" clearable class="f-keyword" @keyup.enter="searchPoems(1)" />
            <el-input v-model="filters.content" placeholder="诗句内容" clearable class="f-content" @keyup.enter="searchPoems(1)" />
            <div class="filter-actions">
              <el-button type="primary" :icon="Search" :loading="loading" @click="searchPoems(1)">搜索</el-button>
              <el-button :icon="Refresh" :disabled="loading" @click="resetPoemFilters">重置</el-button>
            </div>
          </div>

          <div class="search-results" :aria-busy="loading ? 'true' : 'false'">
            <div
              class="search-results-body"
              :aria-hidden="loading ? 'true' : undefined"
              :inert="loading ? true : undefined"
            >
              <el-table v-loading="loading" element-loading-text="正在搜索…" :data="poems">
                <template #empty>
                  <el-empty v-if="!loading" :description="poemEmptyDescription" :image-size="72">
                    <template #extra>
                      <el-button v-if="searchError" @click="searchPoems(poemPage)">重试</el-button>
                      <el-button v-else-if="hasActiveFilters" @click="resetPoemFilters">清空筛选</el-button>
                      <el-button type="primary" plain @click="$router.push('/poems/mine')">添加诗词</el-button>
                    </template>
                  </el-empty>
                </template>
                <el-table-column label="作品名称" min-width="160">
                  <template #default="{ row }">
                    <div class="title-cell">
                      <span class="poem-text title-text">{{ row.title }}</span>
                      <el-tag v-if="row.created_by" size="small" type="warning" effect="plain" class="mine-tag">
                        {{ row.can_manage ? '我的投稿' : '用户投稿' }}
                      </el-tag>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column prop="author" label="作者" width="100" />
                <el-table-column prop="dynasty" label="朝代" width="80" />
                <el-table-column prop="genre" label="文体" width="70" />
                <el-table-column label="正文" min-width="240">
                  <template #default="{ row }">
                    <span class="poem-text excerpt">{{ row.content }}</span>
                  </template>
                </el-table-column>
                <el-table-column prop="line_count" label="诗句数" width="80" />
                <el-table-column label="核验状态" width="100">
                  <template #default="{ row }">
                    <el-tag :type="VERIFICATION_TAG_TYPES[row.verification_status] || 'info'" size="small" effect="plain">
                      {{ VERIFICATION_LABELS[row.verification_status] || row.verification_status }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="操作" width="112" fixed="right">
                  <template #default="{ row }">
                    <el-button size="small" @click="openDetail(row.id)">查看全文</el-button>
                  </template>
                </el-table-column>
              </el-table>

              <div class="pager">
                <el-pagination
                  layout="total, prev, pager, next"
                  :total="poemTotal"
                  :page-size="poemPageSize"
                  :current-page="poemPage"
                  :disabled="loading"
                  @current-change="searchPoems"
                />
              </div>
            </div>
          </div>
        </el-tab-pane>

        <!-- 令字查句 -->
        <el-tab-pane label="令字查句" name="keyword">
          <div class="filter-bar">
            <el-input
              v-model="kwChar"
              placeholder="输入单个汉字"
              maxlength="1"
              clearable
              class="f-keyword-search"
              @keyup.enter="searchByKeyword(1)"
            />
            <el-button type="primary" :icon="Search" :loading="kwLoading" @click="searchByKeyword(1)">查询含该字的诗句</el-button>
          </div>
          <div class="search-results" :aria-busy="kwLoading ? 'true' : 'false'">
            <div
              class="search-results-body"
              :aria-hidden="kwLoading ? 'true' : undefined"
              :inert="kwLoading ? true : undefined"
            >
              <el-table v-loading="kwLoading" element-loading-text="正在查询…" :data="kwLines">
                <template #empty>
                  <el-empty v-if="!kwLoading" :description="kwEmptyDescription" :image-size="72">
                    <template v-if="kwError" #extra>
                      <el-button @click="searchByKeyword(kwPage)">重试</el-button>
                    </template>
                  </el-empty>
                </template>
                <el-table-column label="诗句" min-width="220">
                  <template #default="{ row }">
                    <span class="poem-text kw-line">{{ row.original_text }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="作品" min-width="160">
                  <template #default="{ row }">{{ row.poem?.author }}《{{ row.poem?.title }}》</template>
                </el-table-column>
                <el-table-column label="朝代" width="80">
                  <template #default="{ row }">{{ row.poem?.dynasty }}</template>
                </el-table-column>
                <el-table-column label="操作" width="112" fixed="right">
                  <template #default="{ row }">
                    <el-button size="small" @click="openDetail(row.poem?.id)">查看作品</el-button>
                  </template>
                </el-table-column>
              </el-table>
              <div class="pager">
                <el-pagination
                  layout="total, prev, pager, next"
                  :total="kwTotal"
                  :page-size="kwPageSize"
                  :current-page="kwPage"
                  :disabled="kwLoading"
                  @current-change="searchByKeyword"
                />
              </div>
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- 作品详情 -->
    <el-dialog
      v-model="detailVisible"
      :title="detail ? `《${detail.title}》` : '作品详情'"
      width="min(760px, 94vw)"
      top="6vh"
    >
      <template v-if="detail">
        <el-descriptions :column="2" border size="small" class="detail-desc">
          <el-descriptions-item label="作者">{{ detail.author }}</el-descriptions-item>
          <el-descriptions-item label="朝代">{{ detail.dynasty }}</el-descriptions-item>
          <el-descriptions-item label="文体">{{ detail.genre }}</el-descriptions-item>
          <el-descriptions-item label="核验状态">
            <el-tag :type="VERIFICATION_TAG_TYPES[detail.verification_status] || 'info'" size="small" effect="plain">
              {{ VERIFICATION_LABELS[detail.verification_status] || detail.verification_status }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="来源">{{ detail.source || '-' }}</el-descriptions-item>
          <el-descriptions-item label="添加时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.created_by" label="投稿者">
            {{ detail.created_by.username }}
            <el-tag v-if="detail.can_manage" size="small" type="warning" effect="plain" class="owner-tag">我的投稿</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="质量标记" :span="detail.created_by ? 1 : 2">
            {{ detail.quality_flag === 'ANOMALY' ? '异常待核验：' + (detail.quality_note || '') : '正常' }}
          </el-descriptions-item>
        </el-descriptions>

        <h4 class="detail-title poem-text">作品正文</h4>
        <div class="detail-content poem-text">
          <p v-for="(para, idx) in detail.content.split('\n')" :key="idx">{{ para }}</p>
        </div>

        <h4 class="detail-title">拆分诗句（{{ detail.lines.length }} 句）</h4>
        <div class="lines-wrap">
          <el-tag v-for="line in detail.lines" :key="line.id" effect="plain" class="line-tag poem-text">
            {{ line.original_text }}
          </el-tag>
        </div>

        <h4 class="detail-title">来源与核验信息</h4>
        <el-table v-if="detail.sources.length" :data="detail.sources" size="small">
          <el-table-column label="来源" min-width="120">
            <template #default="{ row }">
              <div>{{ row.source_name }}</div>
              <div class="muted small">{{ row.source_type }}</div>
            </template>
          </el-table-column>
          <el-table-column label="链接" min-width="150">
            <template #default="{ row }">
              <template v-if="row.source_url">
                <a :href="row.source_url" target="_blank" rel="noopener noreferrer" class="src-link">
                  查看来源
                </a>
              </template>
              <span v-else class="muted small">-</span>
              <div class="muted small" v-if="row.source_version">
                版本 {{ row.source_version.slice(0, 10) }}…
              </div>
              <div class="muted small" v-if="row.source_revision">revid {{ row.source_revision }}</div>
            </template>
          </el-table-column>
          <el-table-column label="许可 / 底本" min-width="150">
            <template #default="{ row }">
              <div class="small">{{ row.license || '-' }}</div>
              <div class="muted small">{{ row.base_edition || '' }}</div>
            </template>
          </el-table-column>
          <el-table-column label="核验" min-width="170">
            <template #default="{ row }">
              <el-tag :type="VERIFICATION_TAG_TYPES[row.verification_status] || 'info'" size="small" effect="plain">
                {{ VERIFICATION_LABELS[row.verification_status] || row.verification_status }}
              </el-tag>
              <div class="muted small note-text">{{ row.verification_note || '' }}</div>
              <div class="muted small">获取时间：{{ formatTime(row.fetched_at) }}</div>
              <div class="muted small" v-if="row.verified_at">核验时间：{{ formatTime(row.verified_at) }}</div>
            </template>
          </el-table-column>
        </el-table>
        <p v-else class="muted small no-source">暂无来源信息</p>
      </template>
      <template v-if="detail?.can_manage" #footer>
        <el-button type="primary" plain :icon="DocumentAdd" @click="$router.push('/poems/mine')">
          管理我的诗词
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { DocumentAdd, Refresh, Search } from '@element-plus/icons-vue'
import { poemApi } from '@/api'
import {
  VERIFICATION_LABELS,
  VERIFICATION_TAG_TYPES,
  formatTime,
} from '@/utils/format'

const dynasties = ['唐', '宋', '元', '五代', '先秦', '汉', '清']
const activeTab = ref('poems')

const filters = reactive({ title: '', author: '', dynasty: '', keyword: '', content: '' })
const poems = ref([])
const poemTotal = ref(0)
const poemPage = ref(1)
const poemPageSize = 10
const loading = ref(false)
const searchError = ref('')
let poemRequestSeq = 0
let poemAbortController = null

const kwChar = ref('')
const kwLines = ref([])
const kwTotal = ref(0)
const kwPage = ref(1)
const kwPageSize = 10
const kwLoading = ref(false)
const kwSearched = ref(false)
const kwNotFoundKeyword = ref(false)
const kwLastChar = ref('')
const kwError = ref('')
let kwRequestSeq = 0
let kwAbortController = null

const detailVisible = ref(false)
const detail = ref(null)

const hasActiveFilters = computed(() =>
  ['title', 'author', 'dynasty', 'keyword', 'content'].some((key) => (filters[key] || '').trim()),
)

const poemEmptyDescription = computed(() => {
  if (searchError.value) return `搜索失败：${searchError.value}`
  if (hasActiveFilters.value) return '没有找到符合条件的作品'
  return '诗词库中暂无作品'
})

const kwEmptyDescription = computed(() => {
  if (kwError.value) return `查询失败：${kwError.value}`
  if (!kwSearched.value) return '请输入单个汉字查询'
  if (kwNotFoundKeyword.value) return `令字库中没有「${kwLastChar.value}」`
  return `未找到包含「${kwLastChar.value}」的诗句`
})

async function searchPoems(page = 1) {
  const keyword = (filters.keyword || '').trim()
  if (keyword && !/^[一-鿿]$/.test(keyword)) {
    ElMessage.warning('请输入单个汉字')
    return
  }
  const requestSeq = ++poemRequestSeq
  if (poemAbortController) poemAbortController.abort()
  const controller = new AbortController()
  poemAbortController = controller
  poemPage.value = page
  loading.value = true
  searchError.value = ''
  try {
    const params = { page: poemPage.value, page_size: poemPageSize }
    for (const key of ['title', 'author', 'dynasty', 'content']) {
      const v = (filters[key] || '').trim()
      if (v) params[key] = v
    }
    if (keyword) params.keyword = keyword
    const data = await poemApi.search(params, { signal: controller.signal })
    if (requestSeq !== poemRequestSeq) return
    poems.value = Array.isArray(data.items) ? data.items : []
    poemTotal.value = Number(data.total) || 0
  } catch (e) {
    if (requestSeq !== poemRequestSeq) return
    if (e.code === 'ERR_CANCELED' || e.name === 'CanceledError') return
    poems.value = []
    poemTotal.value = 0
    searchError.value = e.message || '搜索失败'
    ElMessage.error(searchError.value)
  } finally {
    if (requestSeq === poemRequestSeq) {
      loading.value = false
      if (poemAbortController === controller) poemAbortController = null
    }
  }
}

function resetPoemFilters() {
  filters.title = ''
  filters.author = ''
  filters.dynasty = ''
  filters.keyword = ''
  filters.content = ''
  searchPoems(1)
}

async function searchByKeyword(page = 1) {
  const ch = (kwChar.value || '').trim()
  if (!/^[一-鿿]$/.test(ch)) {
    ElMessage.warning('请输入单个汉字')
    return
  }
  const requestSeq = ++kwRequestSeq
  if (kwAbortController) kwAbortController.abort()
  const controller = new AbortController()
  kwAbortController = controller
  kwPage.value = page
  kwLoading.value = true
  kwError.value = ''
  kwSearched.value = false
  kwNotFoundKeyword.value = false
  kwLastChar.value = ch
  try {
    const data = await poemApi.keywordLines(
      ch,
      { page: kwPage.value, page_size: kwPageSize },
      { signal: controller.signal },
    )
    if (requestSeq !== kwRequestSeq) return
    kwLines.value = Array.isArray(data.items) ? data.items : []
    kwTotal.value = Number(data.total) || 0
    kwSearched.value = true
  } catch (e) {
    if (requestSeq !== kwRequestSeq) return
    if (e.code === 'ERR_CANCELED' || e.name === 'CanceledError') return
    kwLines.value = []
    kwTotal.value = 0
    kwSearched.value = true
    if (e.code === 5002) {
      kwNotFoundKeyword.value = true
      ElMessage.info(`令字库中没有「${ch}」`)
    } else {
      kwError.value = e.message || '查询失败'
      ElMessage.error(kwError.value)
    }
  } finally {
    if (requestSeq === kwRequestSeq) {
      kwLoading.value = false
      if (kwAbortController === controller) kwAbortController = null
    }
  }
}

async function openDetail(id) {
  if (!id) return
  try {
    detail.value = await poemApi.detail(id)
    detailVisible.value = true
  } catch (e) {
    ElMessage.error(e.message || '加载详情失败')
  }
}

onMounted(() => searchPoems(1))

onBeforeUnmount(() => {
  if (poemAbortController) poemAbortController.abort()
  if (kwAbortController) kwAbortController.abort()
})
</script>

<style scoped>
.poem-library-page {
  max-width: 1160px;
}

.head-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.library-panel {
  padding-top: 14px;
}

.library-panel :deep(.el-tabs__header) {
  margin-bottom: 16px;
}

.library-panel :deep(.el-tabs__item) {
  font-family: var(--serif);
  font-size: 15px;
  letter-spacing: 0.04em;
}

.f-title { width: 150px; }
.f-author { width: 120px; }
.f-dynasty { width: 110px; }
.f-keyword { width: 150px; }
.f-content { width: 170px; }
.f-keyword-search { width: 190px; }

.filter-actions {
  display: flex;
  gap: 8px;
}

.title-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.title-text {
  font-weight: 700;
}

.mine-tag {
  flex-shrink: 0;
}

.excerpt {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 14px;
  line-height: 1.6;
  color: var(--ink-soft);
}

.kw-line {
  font-size: 16px;
  color: var(--ink);
}

.detail-desc {
  margin-bottom: 12px;
}

.owner-tag {
  margin-left: 6px;
}

.detail-title {
  margin: 16px 0 8px;
  font-family: var(--serif);
  letter-spacing: 0.06em;
  color: var(--ink);
}

.detail-content {
  background: var(--card-soft);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  padding: 14px 18px;
  font-size: 17px;
  line-height: 2;
}

.detail-content p {
  margin: 0;
}

.lines-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  max-height: 170px;
  overflow-y: auto;
}

.line-tag {
  font-size: 14px;
}

.src-link {
  font-size: 13px;
}

.note-text {
  white-space: normal;
  line-height: 1.4;
}

.no-source {
  margin: 0;
  padding: 12px 14px;
  border: 1px dashed var(--line);
  border-radius: var(--radius-sm);
  background: var(--card-soft);
}

:deep(.el-table__empty-block) {
  min-height: 200px;
}

@media (max-width: 640px) {
  .filter-actions {
    width: 100%;
  }

  .filter-actions .el-button {
    flex: 1;
  }

  .detail-content {
    font-size: 16px;
    padding: 12px 14px;
  }
}
</style>
