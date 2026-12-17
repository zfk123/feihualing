<template>
  <div class="page my-poems-page">
    <div class="page-head">
      <div>
        <h2 class="page-title">我的诗词</h2>
        <p class="page-subtitle">投稿的诗词会进入题库，可用于对局；仅本人可修改或删除。</p>
      </div>
      <div class="head-actions">
        <el-button :icon="Reading" @click="$router.push('/poems')">诗词库</el-button>
        <el-button :icon="Refresh" @click="loadMine(currentPage)">刷新</el-button>
      </div>
    </div>

    <div class="manage-grid">
      <!-- 添加 / 修改表单 -->
      <section ref="formPanelRef" class="panel editor-panel" aria-labelledby="poem-form-title">
        <div class="editor-head">
          <div>
            <h3 id="poem-form-title" class="section-title">
              {{ editingId ? '修改诗词' : '添加诗词' }}
            </h3>
            <p class="muted small editor-sub">
              {{
                editingId
                  ? `正在编辑《${editingOriginalTitle}》，保存后立即生效`
                  : '添加后进入题库，可用于对局与机器人选句'
              }}
            </p>
          </div>
          <el-tag v-if="editingId" type="warning" effect="plain">编辑中</el-tag>
        </div>

        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" class="poem-form" @submit.prevent>
          <div class="form-row two">
            <el-form-item label="诗词标题" prop="title">
              <el-input
                v-model="form.title"
                maxlength="255"
                show-word-limit
                placeholder="如：静夜思"
                autocomplete="off"
              />
            </el-form-item>
            <el-form-item label="作者" prop="author">
              <el-input
                v-model="form.author"
                maxlength="120"
                placeholder="如：李白（留空记为「佚名」）"
                autocomplete="off"
              />
            </el-form-item>
          </div>

          <div class="form-row two">
            <el-form-item label="朝代" prop="dynasty">
              <el-select
                v-model="form.dynasty"
                filterable
                allow-create
                default-first-option
                placeholder="选择或输入朝代"
                style="width: 100%"
              >
                <el-option v-for="d in dynastyOptions" :key="d" :label="d" :value="d" />
              </el-select>
            </el-form-item>
            <el-form-item label="文体" prop="genre">
              <el-select
                v-model="form.genre"
                filterable
                allow-create
                default-first-option
                placeholder="选择或输入文体"
                style="width: 100%"
              >
                <el-option v-for="g in genreOptions" :key="g" :label="g" :value="g" />
              </el-select>
            </el-form-item>
          </div>

          <el-form-item label="来源 / 出处" prop="source">
            <el-input
              v-model="form.source"
              maxlength="255"
              placeholder="选填，如：用户原创（默认「用户投稿」）"
              autocomplete="off"
            />
          </el-form-item>

          <el-form-item label="诗词正文" prop="content">
            <el-input
              v-model="form.content"
              type="textarea"
              :rows="8"
              resize="vertical"
              maxlength="5000"
              show-word-limit
              placeholder="每句以标点断句，可换行分段。&#10;例：床前明月光，疑是地上霜。"
            />
          </el-form-item>

          <div class="split-preview" aria-live="polite">
            <div class="split-head">
              <span class="split-label">拆分预览</span>
              <span v-if="previewLines.length" class="muted small">共 {{ previewLines.length }} 句</span>
              <span v-else class="muted small">输入正文后自动拆分</span>
            </div>
            <div v-if="previewLines.length" class="split-tags">
              <el-tag
                v-for="(line, idx) in previewLines"
                :key="`${idx}-${line}`"
                size="small"
                effect="plain"
                :type="hanziCount(line) > 80 ? 'danger' : 'info'"
                class="poem-text split-tag"
              >
                {{ line }}
              </el-tag>
            </div>
            <p v-if="hasOverlongLine" class="split-warning">标红句子超过 80 字，请断句</p>
          </div>

          <div class="form-actions">
            <el-button type="primary" size="large" :loading="saving" :icon="editingId ? Checked : Plus" @click="submit">
              {{ editingId ? '保存修改' : '添加到题库' }}
            </el-button>
            <el-button v-if="editingId" size="large" @click="cancelEdit">取消修改</el-button>
            <el-button v-else size="large" @click="resetForm">重置</el-button>
          </div>
        </el-form>
      </section>

      <!-- 我添加的诗词 -->
      <section class="panel list-panel" aria-labelledby="my-poems-list-title">
        <div class="list-head">
          <h3 id="my-poems-list-title" class="section-title">
            我添加的诗词
            <span class="count-badge">{{ total }}</span>
          </h3>
        </div>

        <div v-loading="loading" class="list-body" aria-busy="loading">
          <el-empty
            v-if="!loading && !items.length"
            description="暂无投稿"
            :image-size="72"
          >
            <template #extra>
              <el-button type="primary" plain @click="focusForm">开始添加</el-button>
            </template>
          </el-empty>

          <article v-for="item in items" :key="item.id" class="my-poem-card" :class="{ editing: editingId === item.id }">
            <header class="poem-head">
              <div class="poem-title-wrap">
                <h4 class="poem-title poem-text">{{ item.title }}</h4>
                <span class="poem-author muted small">{{ item.author }} · {{ item.dynasty }} · {{ item.genre }}</span>
              </div>
              <div class="poem-actions">
                <el-button size="small" :icon="EditPen" aria-label="修改诗词" @click="startEdit(item)">修改</el-button>
                <el-button
                  size="small"
                  type="danger"
                  plain
                  :icon="Delete"
                  :loading="deletingId === item.id"
                  aria-label="删除诗词"
                  @click="remove(item)"
                >
                  删除
                </el-button>
              </div>
            </header>
            <p class="poem-excerpt poem-text">{{ item.content }}</p>
            <footer class="poem-meta muted small">
              <span class="meta-chip">{{ item.line_count }} 句</span>
              <span class="meta-chip">来源：{{ item.source || '用户投稿' }}</span>
              <span class="meta-chip">添加于 {{ formatTime(item.created_at) }}</span>
            </footer>
          </article>

          <div v-if="total > pageSize" class="pager">
            <el-pagination
              layout="total, prev, pager, next"
              :total="total"
              :page-size="pageSize"
              :current-page="currentPage"
              @current-change="loadMine"
            />
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Checked, Delete, EditPen, Plus, Reading, Refresh } from '@element-plus/icons-vue'
import { poemApi } from '@/api'
import { formatTime } from '@/utils/format'

const dynastyOptions = ['唐', '宋', '元', '五代', '先秦', '汉', '清', '明', '近现代', '未知']
const genreOptions = ['诗', '词', '曲', '诗经', '楚辞', '赋', '乐府', '其他']
const SPLIT_DELIMS = new Set('，。！？；：、,.;!?:!?…')
const HANZI_RE = /[\u4e00-\u9fff\u3400-\u4dbf]/g

const formPanelRef = ref()
const formRef = ref()
const saving = ref(false)
const loading = ref(false)
const deletingId = ref(null)
const editingId = ref(null)
const editingOriginalTitle = ref('')
const items = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = 6

const form = reactive({
  title: '',
  author: '',
  dynasty: '唐',
  genre: '诗',
  source: '',
  content: '',
})

function hanziCount(text) {
  return (String(text || '').match(HANZI_RE) || []).length
}

function previewSplit(content) {
  const lines = []
  for (const rawLine of String(content || '').split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line) continue
    let buf = ''
    for (const ch of line) {
      buf += ch
      if (SPLIT_DELIMS.has(ch)) {
        const seg = buf.trim()
        buf = ''
        if (seg && HANZI_RE.test(seg)) lines.push(seg)
        HANZI_RE.lastIndex = 0
      }
    }
    const tail = buf.trim()
    if (tail && HANZI_RE.test(tail)) lines.push(tail)
    HANZI_RE.lastIndex = 0
  }
  return lines
}

const previewLines = computed(() => previewSplit(form.content))
const hasOverlongLine = computed(() => previewLines.value.some((line) => hanziCount(line) > 80))

function contentValidator(_rule, value, callback) {
  const content = (value || '').trim()
  if (!content) return callback(new Error('请输入诗词正文'))
  if (content.length > 5000) return callback(new Error('正文不能超过 5000 个字符'))
  const segs = previewSplit(content)
  if (!segs.length) return callback(new Error('正文须包含汉字并断句'))
  if (segs.length > 500) return callback(new Error('正文最多 500 句'))
  if (segs.some((line) => hanziCount(line) > 80)) {
    return callback(new Error('单句不能超过 80 个汉字'))
  }
  callback()
}

const rules = {
  title: [
    { required: true, message: '请输入诗词标题', trigger: 'blur' },
    {
      validator: (_r, value, callback) => {
        const v = (value || '').trim()
        if (!v) return callback(new Error('请输入诗词标题'))
        if (/[\r\n]/.test(v)) return callback(new Error('标题不能换行'))
        if (v.length > 255) return callback(new Error('标题不能超过 255 个字符'))
        callback()
      },
      trigger: 'blur',
    },
  ],
  author: [
    {
      validator: (_r, value, callback) => {
        const v = (value || '').trim()
        if (/[\r\n]/.test(v)) return callback(new Error('作者不能换行'))
        if (v.length > 120) return callback(new Error('作者不能超过 120 个字符'))
        callback()
      },
      trigger: 'blur',
    },
  ],
  dynasty: [{ required: true, message: '请选择或输入朝代', trigger: 'change' }],
  genre: [{ required: true, message: '请选择或输入文体', trigger: 'change' }],
  source: [
    {
      validator: (_r, value, callback) => {
        const v = (value || '').trim()
        if (/[\r\n]/.test(v)) return callback(new Error('来源不能换行'))
        if (v.length > 255) return callback(new Error('来源不能超过 255 个字符'))
        callback()
      },
      trigger: 'blur',
    },
  ],
  content: [{ validator: contentValidator, trigger: 'blur' }],
}

function clearValidation() {
  nextTick(() => formRef.value?.clearValidate())
}

function resetForm() {
  editingId.value = null
  editingOriginalTitle.value = ''
  form.title = ''
  form.author = ''
  form.dynasty = '唐'
  form.genre = '诗'
  form.source = ''
  form.content = ''
  clearValidation()
}

function cancelEdit() {
  resetForm()
}

function focusForm() {
  formPanelRef.value?.scrollIntoView({ block: 'start' })
  nextTick(() => {
    const firstInput = formPanelRef.value?.querySelector('input')
    firstInput?.focus()
  })
}

function startEdit(item) {
  editingId.value = item.id
  editingOriginalTitle.value = item.title
  form.title = item.title || ''
  form.author = item.author || ''
  form.dynasty = item.dynasty || '唐'
  form.genre = item.genre || '诗'
  form.source = item.source || ''
  form.content = item.content || ''
  clearValidation()
  formPanelRef.value?.scrollIntoView({ block: 'start' })
}

async function loadMine(page = 1) {
  currentPage.value = page
  loading.value = true
  try {
    const data = await poemApi.mine({ page: currentPage.value, page_size: pageSize })
    items.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message || '加载失败')
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    const payload = {
      title: form.title.trim(),
      author: form.author.trim(),
      dynasty: form.dynasty.trim(),
      genre: form.genre.trim(),
      source: form.source.trim(),
      content: form.content.trim(),
    }
    if (editingId.value) {
      const updated = await poemApi.update(editingId.value, payload)
      ElMessage.success(`《${updated.title}》已保存`)
      resetForm()
      await loadMine(currentPage.value)
    } else {
      await poemApi.create(payload)
      ElMessage.success('已添加到题库')
      resetForm()
      await loadMine(1)
    }
  } catch (e) {
    // 失败时保留用户输入，仅提示错误信息
    ElMessage.error(e.message || (editingId.value ? '保存失败' : '添加失败'))
  } finally {
    saving.value = false
  }
}

async function remove(item) {
  try {
    await ElMessageBox.confirm(
      `确定删除《${item.title}》？删除后将从题库移除且不可恢复。`,
      '删除诗词',
      { confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch (e) {
    return
  }
  deletingId.value = item.id
  try {
    await poemApi.remove(item.id)
    ElMessage.success('已删除')
    if (editingId.value === item.id) cancelEdit()
    const nextPage = items.value.length === 1 && currentPage.value > 1 ? currentPage.value - 1 : currentPage.value
    await loadMine(nextPage)
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  } finally {
    deletingId.value = null
  }
}

onMounted(() => loadMine(1))
</script>

<style scoped>
.my-poems-page {
  max-width: 1180px;
}

.head-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.manage-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr);
  gap: 18px;
  align-items: start;
}

.editor-panel {
  position: sticky;
  top: calc(var(--header-height) + 16px);
}

.editor-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.editor-head .section-title {
  margin-bottom: 4px;
}

.editor-sub {
  margin: 0;
  line-height: 1.6;
}

.form-row.two {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.poem-form :deep(.el-form-item__label) {
  font-weight: 600;
  color: var(--ink);
  padding-bottom: 4px;
}

.split-preview {
  border: 1px dashed var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--card-soft);
  padding: 10px 12px;
  margin-bottom: 16px;
}

.split-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}

.split-label {
  font-family: var(--serif);
  font-weight: 700;
  font-size: 13px;
  color: var(--ink-soft);
  letter-spacing: 0.08em;
}

.split-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-height: 110px;
  overflow-y: auto;
}

.split-tag {
  font-size: 13px;
  max-width: 100%;
  white-space: normal;
  height: auto;
  line-height: 1.5;
  padding: 2px 8px;
}

.split-warning {
  margin: 8px 0 0;
  color: var(--accent);
  font-size: 12px;
}

.form-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.list-panel {
  min-height: 320px;
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 6px;
}

.list-head .section-title {
  margin: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}

.count-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  height: 22px;
  padding: 0 7px;
  border-radius: 999px;
  background: var(--accent-wash);
  color: var(--accent-strong);
  font-family: var(--sans);
  font-size: 12px;
  font-weight: 700;
}

.list-body {
  min-height: 220px;
}

.my-poem-card {
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  background: var(--card-soft);
  padding: 14px 16px;
  margin-top: 12px;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, background 0.2s ease;
}

.my-poem-card:hover {
  border-color: var(--gold-soft);
  box-shadow: var(--shadow-sm);
}

.my-poem-card.editing {
  border-color: var(--accent-soft);
  background: var(--accent-wash);
}

.poem-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
  flex-wrap: wrap;
}

.poem-title-wrap {
  min-width: 0;
}

.poem-title {
  margin: 0 0 2px;
  font-size: 17px;
  letter-spacing: 0.06em;
  color: var(--ink);
}

.poem-author {
  display: inline-block;
}

.poem-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.poem-excerpt {
  margin: 8px 0 10px;
  color: var(--ink-soft);
  font-size: 14px;
  line-height: 1.8;
  white-space: pre-line;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.poem-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  border-top: 1px dashed var(--line);
  padding-top: 8px;
}

.meta-chip + .meta-chip::before {
  content: '·';
  margin-right: 10px;
  color: var(--line-strong);
}

@media (max-width: 960px) {
  .manage-grid {
    grid-template-columns: 1fr;
  }

  .editor-panel {
    position: static;
  }
}

@media (max-width: 560px) {
  .form-row.two {
    grid-template-columns: 1fr;
    gap: 0;
  }
}
</style>
