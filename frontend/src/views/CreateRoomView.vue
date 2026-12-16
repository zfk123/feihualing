<template>
  <div class="page narrow">
    <div class="page-head">
      <div>
        <h2 class="page-title">{{ botMode ? '人机对战' : '创建房间' }}</h2>
        <p class="page-subtitle">
          {{
            botMode
              ? '创建房间后将自动邀请一位随机风雅名号的机器人入座；你点击「开始游戏」后进入对局'
              : '设置房间信息后创建，等待另一位玩家加入即可开局'
          }}
        </p>
      </div>
    </div>
    <div class="panel">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="110px" label-position="left">
        <el-form-item label="房间名称" prop="room_name">
          <el-input v-model="form.room_name" placeholder="2~30 个字符，仅中文、英文和数字" maxlength="30" show-word-limit />
        </el-form-item>
        <el-form-item label="令字模式" prop="keyword_mode">
          <el-radio-group v-model="form.keyword_mode">
            <el-radio value="RANDOM">随机令字</el-radio>
            <el-radio value="CUSTOM">自定义令字</el-radio>
          </el-radio-group>
          <div class="tip muted small">
            {{ form.keyword_mode === 'RANDOM' ? '开局时由系统从可玩令字库中随机抽取令字' : '由房主指定一个令字，须为令字库中的合法单字' }}
          </div>
        </el-form-item>
        <el-form-item v-if="form.keyword_mode === 'CUSTOM'" label="自定义令字" prop="custom_keyword">
          <el-input v-model="form.custom_keyword" placeholder="输入单个汉字，如：月" maxlength="1" style="width: 160px" />
          <span class="tip muted small">该字须在合法令字库中（出现在不少于 20 条诗句中的汉字），否则无法创建</span>
        </el-form-item>
        <el-form-item label="回合时限" prop="timeout_seconds">
          <el-select v-model="form.timeout_seconds" style="width: 160px">
            <el-option v-for="sec in timeoutOptions" :key="sec" :label="`${sec} 秒`" :value="sec" />
          </el-select>
          <span class="tip muted small">每回合答题时间，范围 30~120 秒，默认 60 秒</span>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" size="large" :loading="submitting" @click="submit">
            {{ botMode ? '创建并邀请机器人' : '创建房间' }}
          </el-button>
          <el-button size="large" @click="$router.push('/lobby')">返回大厅</el-button>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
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
        if (v.length < 2 || v.length > 30) callback(new Error('房间名称长度需为 2~30 个字符'))
        else if (!/^[一-鿿A-Za-z0-9]+$/.test(v)) callback(new Error('房间名称只能包含中文、英文和数字'))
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
        if (!v || !/^[一-鿿]$/.test(v)) throw new Error('自定义令字必须是单个汉字')
        let data
        try {
          data = await poemApi.keywords({ search: v, playable_only: 'true', page_size: 1 })
        } catch (e) {
          throw new Error('令字库校验失败，请稍后重试')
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
        ElMessage.success('房间创建成功，机器人已入座')
      } catch (e) {
        ElMessage.warning('房间已创建，但邀请机器人失败：' + (e.message || '请稍后重试'))
      }
    } else {
      ElMessage.success('房间创建成功')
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
  max-width: 760px;
}

.tip {
  margin-left: 12px;
}
</style>
