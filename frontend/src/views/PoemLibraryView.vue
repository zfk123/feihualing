<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">诗词库</h2>
        <p class="page-subtitle">
          九万余首真实古诗词，可按作品名称、作者、朝代、令字、诗句内容检索；作品来源可追溯
        </p>
      </div>
    </div>

    <div class="panel">
      <el-tabs v-model="activeTab">
        <!-- 作品检索 -->
        <el-tab-pane label="作品检索" name="poems">
          <div class="filter-bar">
            <el-input v-model="filters.title" placeholder="作品名称" clearable style="width: 150px" @keyup.enter="searchPoems(1)" />
            <el-input v-model="filters.author" placeholder="作者" clearable style="width: 120px" @keyup.enter="searchPoems(1)" />
            <el-select v-model="filters.dynasty" placeholder="朝代" clearable style="width: 110px" @change="searchPoems(1)">
              <el-option v-for="d in dynasties" :key="d" :label="d" :value="d" />
            </el-select>
            <el-input v-model="filters.keyword" placeholder="令字（单个汉字）" maxlength="1" clearable style="width: 150px" @keyup.enter="searchPoems(1)" />
            <el-input v-model="filters.content" placeholder="诗句内容" clearable style="width: 170px" @keyup.enter="searchPoems(1)" />
            <el-button type="primary" :icon="Search" @click="searchPoems(1)">搜索</el-button>
            <el-button :icon="Refresh" @click="resetPoemFilters">重置</el-button>
          </div>

          <el-table v-loading="loading" :data="poems" empty-text="没有找到符合条件的作品">
            <el-table-column label="作品名称" min-width="150">
              <template #default="{ row }">
                <span class="poem-text title-text">{{ row.title }}</span>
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
                <el-tag :type="VERIFICATION_TAG_TYPES[row.verification_status] || 'info'" size="small">
                  {{ VERIFICATION_LABELS[row.verification_status] || row.verification_status }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="110" fixed="right">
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
              @current-change="searchPoems"
            />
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
              style="width: 180px"
              @keyup.enter="searchByKeyword(1)"
            />
            <el-button type="primary" :icon="Search" @click="searchByKeyword(1)">查询含该字的诗句</el-button>
          </div>
          <el-table v-loading="kwLoading" :data="kwLines" empty-text="请输入令字查询包含该字的诗句">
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
            <el-table-column label="操作" width="110" fixed="right">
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
              @current-change="searchByKeyword"
            />
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- 作品详情 -->
    <el-dialog v-model="detailVisible" :title="detail ? `《${detail.title}》` : '作品详情'" width="760px" top="6vh">
      <template v-if="detail">
        <el-descriptions :column="2" border size="small" class="detail-desc">
          <el-descriptions-item label="作者">{{ detail.author }}</el-descriptions-item>
          <el-descriptions-item label="朝代">{{ detail.dynasty }}</el-descriptions-item>
          <el-descriptions-item label="文体">{{ detail.genre }}</el-descriptions-item>
          <el-descriptions-item label="核验状态">
            <el-tag :type="VERIFICATION_TAG_TYPES[detail.verification_status] || 'info'" size="small">
              {{ VERIFICATION_LABELS[detail.verification_status] || detail.verification_status }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="质量标记" :span="2">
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
        <el-table :data="detail.sources" size="small">
          <el-table-column label="来源" min-width="120">
            <template #default="{ row }">
              <div>{{ row.source_name }}</div>
              <div class="muted small">{{ row.source_type }}</div>
            </template>
          </el-table-column>
          <el-table-column label="链接" min-width="150">
            <template #default="{ row }">
              <a :href="row.source_url" target="_blank" rel="noopener noreferrer" class="src-link">
                查看来源
              </a>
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
              <el-tag :type="VERIFICATION_TAG_TYPES[row.verification_status] || 'info'" size="small">
                {{ VERIFICATION_LABELS[row.verification_status] || row.verification_status }}
              </el-tag>
              <div class="muted small note-text">{{ row.verification_note || '' }}</div>
              <div class="muted small">获取：{{ formatTime(row.fetched_at) }}</div>
              <div class="muted small" v-if="row.verified_at">核验：{{ formatTime(row.verified_at) }}</div>
            </template>
          </el-table-column>
        </el-table>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, Search } from '@element-plus/icons-vue'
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

const kwChar = ref('')
const kwLines = ref([])
const kwTotal = ref(0)
const kwPage = ref(1)
const kwPageSize = 10
const kwLoading = ref(false)

const detailVisible = ref(false)
const detail = ref(null)

async function searchPoems(page = 1) {
  poemPage.value = page
  const keyword = (filters.keyword || '').trim()
  if (keyword && !/^[一-鿿]$/.test(keyword)) {
    ElMessage.warning('令字必须是单个汉字')
    return
  }
  loading.value = true
  try {
    const params = { page: poemPage.value, page_size: poemPageSize }
    for (const key of ['title', 'author', 'dynasty', 'content']) {
      const v = (filters[key] || '').trim()
      if (v) params[key] = v
    }
    if (keyword) params.keyword = keyword
    const data = await poemApi.search(params)
    poems.value = data.items
    poemTotal.value = data.total
  } catch (e) {
    ElMessage.error(e.message || '搜索失败')
  } finally {
    loading.value = false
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
  kwPage.value = page
  kwLoading.value = true
  try {
    const data = await poemApi.keywordLines(ch, { page: kwPage.value, page_size: kwPageSize })
    kwLines.value = data.items
    kwTotal.value = data.total
  } catch (e) {
    if (e.code === 5002) {
      kwLines.value = []
      kwTotal.value = 0
      ElMessage.info(`令字库中没有「${ch}」`)
    } else {
      ElMessage.error(e.message || '查询失败')
    }
  } finally {
    kwLoading.value = false
  }
}

async function openDetail(id) {
  if (!id) return
  try {
    detail.value = await poemApi.detail(id)
    detailVisible.value = true
  } catch (e) {
    ElMessage.error(e.message || '加载作品详情失败')
  }
}

onMounted(() => searchPoems(1))
</script>

<style scoped>
.title-text {
  font-weight: 700;
}

.excerpt {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 14px;
  line-height: 1.5;
}

.kw-line {
  font-size: 16px;
}

.detail-desc {
  margin-bottom: 12px;
}

.detail-title {
  margin: 16px 0 8px;
  font-family: var(--serif);
  letter-spacing: 0.06em;
}

.detail-content {
  background: #fbf7ec;
  border: 1px solid var(--line);
  border-radius: 8px;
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
</style>
