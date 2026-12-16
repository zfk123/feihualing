<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">个人中心</h2>
        <p class="page-subtitle">查看账户信息、对战统计并管理密码</p>
      </div>
    </div>

    <div class="profile-grid">
      <div class="panel">
        <h3 class="section-title">账户信息</h3>
        <el-descriptions :column="1" border>
          <el-descriptions-item label="用户名">{{ profile?.username || auth.username }}</el-descriptions-item>
          <el-descriptions-item label="注册时间">{{ formatTime(profile?.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="账户状态">
            <el-tag :type="profile?.is_active === false ? 'danger' : 'success'" size="small">
              {{ profile?.is_active === false ? '已停用' : '正常' }}
            </el-tag>
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <div class="panel">
        <h3 class="section-title">对战统计</h3>
        <div class="stat-grid">
          <div class="stat-card">
            <div class="stat-num">{{ stats.total_games }}</div>
            <div class="stat-label">游戏总次数</div>
          </div>
          <div class="stat-card win">
            <div class="stat-num">{{ stats.wins }}</div>
            <div class="stat-label">胜场</div>
          </div>
          <div class="stat-card lose">
            <div class="stat-num">{{ stats.losses }}</div>
            <div class="stat-label">负场</div>
          </div>
          <div class="stat-card">
            <div class="stat-num">{{ winRateText }}</div>
            <div class="stat-label">胜率</div>
          </div>
          <div class="stat-card">
            <div class="stat-num">{{ stats.valid_submissions }}</div>
            <div class="stat-label">累计有效提交</div>
          </div>
          <div class="stat-card">
            <div class="stat-num">{{ stats.mistake_count }}</div>
            <div class="stat-label">错题数量</div>
          </div>
        </div>
      </div>
    </div>

    <div class="panel password-panel">
      <h3 class="section-title">修改密码</h3>
      <el-form ref="pwdFormRef" :model="pwdForm" :rules="pwdRules" label-width="100px" class="pwd-form">
        <el-form-item label="原密码" prop="old_password">
          <el-input v-model="pwdForm.old_password" type="password" show-password autocomplete="current-password" />
        </el-form-item>
        <el-form-item label="新密码" prop="new_password">
          <el-input v-model="pwdForm.new_password" type="password" show-password autocomplete="new-password" placeholder="8~64 位，需包含字母和数字" />
        </el-form-item>
        <el-form-item label="确认新密码" prop="confirm_password">
          <el-input v-model="pwdForm.confirm_password" type="password" show-password autocomplete="new-password" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="changing" @click="changePassword">确认修改</el-button>
          <span class="muted small pwd-hint">修改成功后需要重新登录</span>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { authApi, userApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { formatTime } from '@/utils/format'

const auth = useAuthStore()
const router = useRouter()
const profile = ref(null)
const stats = ref({
  total_games: 0,
  wins: 0,
  losses: 0,
  win_rate: 0,
  valid_submissions: 0,
  mistake_count: 0,
})
const pwdFormRef = ref()
const changing = ref(false)
const pwdForm = reactive({ old_password: '', new_password: '', confirm_password: '' })

const winRateText = computed(() => {
  const rate = Number(stats.value.win_rate || 0)
  return stats.value.total_games ? `${(rate * 100).toFixed(1)}%` : '0%'
})

const pwdRules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 8, max: 64, message: '密码长度需为 8~64 位', trigger: 'blur' },
    {
      validator: (_r, value, callback) => {
        if (value && !(/[A-Za-z]/.test(value) && /\d/.test(value))) callback(new Error('密码需同时包含字母和数字'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  confirm_password: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_r, value, callback) => {
        if (value !== pwdForm.new_password) callback(new Error('两次输入的密码不一致'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
}

async function load() {
  try {
    const [prof, st] = await Promise.all([userApi.profile(), userApi.statistics()])
    profile.value = prof
    stats.value = st
    auth.user = { id: prof.id, username: prof.username }
    sessionStorage.setItem('fhl_user', JSON.stringify(auth.user))
  } catch (e) {
    ElMessage.error(e.message || '加载个人信息失败')
  }
}

async function changePassword() {
  if (!pwdFormRef.value) return
  const valid = await pwdFormRef.value.validate().catch(() => false)
  if (!valid) return
  changing.value = true
  try {
    await authApi.changePassword({
      old_password: pwdForm.old_password,
      new_password: pwdForm.new_password,
      confirm_password: pwdForm.confirm_password,
    })
    ElMessage.success('密码修改成功，请重新登录')
    auth.clear()
    router.push('/login')
  } catch (e) {
    ElMessage.error(e.message || '修改密码失败')
  } finally {
    changing.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.profile-grid {
  display: grid;
  grid-template-columns: 1fr 1.6fr;
  gap: 16px;
  margin-bottom: 16px;
}

@media (max-width: 860px) {
  .profile-grid {
    grid-template-columns: 1fr;
  }
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.stat-card {
  background: #fbf7ec;
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 16px 10px;
  text-align: center;
}

.stat-num {
  font-size: 26px;
  font-weight: 700;
  font-family: var(--serif);
  color: var(--ink);
  margin-bottom: 4px;
}

.stat-card.win .stat-num {
  color: #4e8a32;
}

.stat-card.lose .stat-num {
  color: var(--accent);
}

.stat-label {
  font-size: 12px;
  color: var(--ink-soft);
}

.password-panel {
  max-width: 620px;
}

.pwd-hint {
  margin-left: 12px;
}
</style>
