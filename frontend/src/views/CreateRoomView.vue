<template>
  <div class="page narrow">
    <div class="page-head">
      <div>
        <h2 class="page-title">{{ botMode ? '人机对战' : '创建房间' }}</h2>
        <p class="page-subtitle">
          {{
            botMode
              ? '创建后自动邀请机器人入座，由你开始游戏'
              : '设置房间信息，创建后等待对手加入'
          }}
        </p>
      </div>
    </div>

    <div class="create-grid">
      <div class="panel form-panel">
        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
          <el-form-item label="房间名称" prop="room_name">
            <el-input
              v-model="form.room_name"
              placeholder="2~30 个字符，仅中文、英文和数字"
              maxlength="30"
              show-word-limit
              autocomplete="off"
            />
          </el-form-item>

          <el-form-item label="令字模式" prop="keyword_mode">
            <el-radio-group v-model="form.keyword_mode">
              <el-radio value="RANDOM">随机令字</el-radio>
              <el-radio value="CUSTOM">自定义令字</el-radio>
            </el-radio-group>
            <div class="tip muted small">
              {{ form.keyword_mode === 'RANDOM' ? '开局随机抽取令字' : '由你指定令字，须在合法令字库中' }}
            </div>
          </el-form-item>

          <el-form-item v-if="form.keyword_mode === 'CUSTOM'" label="自定义令字" prop="custom_keyword">
            <div class="inline-field">
              <el-input
                v-model="form.custom_keyword"
                placeholder="输入单个汉字，如：月"
                maxlength="1"
                class="keyword-input"
              />
              <span class="tip muted small">须在合法令字库中（至少 20 条诗句含该字）</span>
            </div>
          </el-form-item>

          <el-form-item label="回合时限" prop="timeout_seconds">
            <el-select v-model="form.timeout_seconds" class="timeout-select">
              <el-option v-for="sec in timeoutOptions" :key="sec" :label="`${sec} 秒`" :value="sec" />
            </el-select>
          </el-form-item>

          <div class="form-actions">
            <el-button
              type="primary"
              size="large"
              :loading="submitting"
              :icon="botMode ? MagicStick : Plus"
              @click="submit"
            >
              {{ botMode ? '创建并邀请机器人' : '创建房间' }}
            </el-button>
            <el-button size="large" :icon="ArrowLeft" @click="$router.push('/lobby')">返回大厅</el-button>
          </div>
        </el-form>
      </div>

      <aside class="panel aside-panel" aria-label="对局说明">
        <div class="aside-seal-row">
          <span class="keyword-seal aside-seal-sm">诗</span>
          <h3 class="section-title">{{ botMode ? '人机对战说明' : '对局说明' }}</h3>
        </div>
        <ol class="steps">
          <li>
            <span class="step-num">一</span>
            <div>
              <strong>创建房间</strong>
              <p class="muted small">
                {{ botMode ? '系统自动邀请一位机器人入座' : '创建后成为房主，等待对手加入' }}
              </p>
            </div>
          </li>
          <li>
            <span class="step-num">二</span>
            <div>
              <strong>房主开局</strong>
              <p class="muted small">双方就座后由房主开局，随机确定先手</p>
            </div>
          </li>
          <li>
            <span class="step-num">三</span>
            <div>
              <strong>轮流接诗</strong>
              <p class="muted small">限时提交含令字的真实诗句；错句、重复、超时或放弃均判负</p>
            </div>
          </li>
        </ol>
      </aside>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, MagicStick, Plus } from '@element-plus/icons-vue'
import { poemApi, roomApi } from '@/api'

const route = useRoute()
const router = useRouter()
const botMode = computed(() => route.query.mode === 'bot')
const formRef = ref()
const submitting = ref(false)
const timeoutOptions = [30, 45, 60, 75, 90, 105, 120]
const form = reactive({
  room_name: '',
  keyword_mode: 'RANDOM',
  custom_keyword: '',
  timeout_seconds: 60,
})

const rules = {
  room_name: [
    { required: true, message: '请输入房间名称', trigger: 'blur' },
    {
      validator: (_r, value, callback) => {
        const v = (value || '').trim()
        if (v.length < 2 || v.length > 30) callback(new Error('房间名称需为 2~30 个字符'))
        else if (!/^[一-鿿A-Za-z0-9]+$/.test(v)) callback(new Error('房间名称仅限中文、英文和数字'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  keyword_mode: [{ required: true, message: '请选择令字模式', trigger: 'change' }],
  custom_keyword: [
    {
      async validator(_r, value) {
        if (form.keyword_mode !== 'CUSTOM') return
        const v = (value || '').trim()
        if (!v || !/^[一-鿿]$/.test(v)) throw new Error('自定义令字须为单个汉字')
        let data
        try {
          data = await poemApi.keywords({ search: v, playable_only: 'true', page_size: 1 })
        } catch (e) {
          throw new Error('令字库校验失败，请重试')
        }
        const inLib = (data.items || []).some((it) => it.character === v && it.is_playable)
        if (!inLib) throw new Error(`「${v}」不在合法令字库中，请重新输入`)
      },
      trigger: 'blur',
    },
  ],
  timeout_seconds: [{ required: true, message: '请选择回合时限', trigger: 'change' }],
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  submitting.value = true
  try {
    const payload = {
      room_name: form.room_name.trim(),
      keyword_mode: form.keyword_mode,
      timeout_seconds: form.timeout_seconds,
    }
    if (form.keyword_mode === 'CUSTOM') {
      payload.custom_keyword = form.custom_keyword.trim()
    }
    const room = await roomApi.create(payload)
    if (botMode.value) {
      try {
        await roomApi.addBot(room.id)
        ElMessage.success('房间已创建，机器人已入座')
      } catch (e) {
        ElMessage.warning('房间已创建，邀请机器人失败：' + (e.message || '请重试'))
      }
    } else {
      ElMessage.success('房间已创建')
    }
    router.push(`/rooms/${room.id}`)
  } catch (e) {
    ElMessage.error(e.message || '创建房间失败')
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.narrow {
  max-width: 980px;
}

.create-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 0.85fr);
  gap: 16px;
  align-items: start;
}

.form-panel {
  padding: 24px 26px;
}

.form-panel :deep(.el-form-item__label) {
  font-weight: 600;
  color: var(--ink);
  padding-bottom: 4px;
}

.tip {
  display: block;
  width: 100%;
  margin-top: 6px;
  margin-left: 0;
  line-height: 1.65;
}

.inline-field {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  width: 100%;
}

.keyword-input {
  width: 150px;
}

.timeout-select {
  width: 160px;
}

.form-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 4px;
}

.aside-panel {
  background:
    radial-gradient(circle at 100% 0%, rgba(199, 168, 109, 0.16), transparent 46%),
    var(--card-soft);
  border-color: var(--line-strong);
}

.aside-seal-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}

.aside-seal-row .section-title {
  margin: 0;
}

.aside-seal-row .section-title::before {
  display: none;
}

.aside-seal-sm {
  width: 30px;
  height: 30px;
  font-size: 16px;
  border-radius: 7px;
}

.steps {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.steps li {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.step-num {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  border: 1px solid var(--gold-soft);
  background: var(--card);
  color: var(--gold);
  font-family: var(--serif);
  font-size: 13px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.steps strong {
  display: block;
  font-size: 14px;
  color: var(--ink);
  margin-bottom: 2px;
}

.steps p {
  margin: 0;
  line-height: 1.65;
}

.aside-note {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px dashed var(--line-strong);
}

.aside-note p {
  margin: 0 0 4px;
  line-height: 1.65;
}

@media (max-width: 820px) {
  .create-grid {
    grid-template-columns: 1fr;
  }

  .form-panel {
    padding: 18px;
  }
}
</style>
