<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">个人中心</h2>
        <p class="page-subtitle">账户、头像与对战统计</p>
      </div>
    </div>

    <div class="profile-grid">
      <div class="panel">
        <h3 class="section-title">账户信息</h3>
        <div class="account-banner">
          <UserAvatar :user="avatarUser" :size="64" />
          <div class="account-main">
            <div class="account-name poem-text">{{ profile?.username || auth.username }}</div>
            <div class="avatar-actions">
              <input
                ref="avatarInputRef"
                type="file"
                class="visually-hidden"
                accept="image/png,image/jpeg,image/webp,image/gif"
                aria-label="选择头像图片"
                @change="onAvatarFileChange"
              />
              <el-button
                size="small"
                type="primary"
                :icon="Upload"
                :loading="uploading"
                :disabled="resetting"
                @click="chooseAvatar"
              >
                上传头像
              </el-button>
              <el-button
                size="small"
                :icon="RefreshLeft"
                :loading="resetting"
                :disabled="!profile?.avatar_url || uploading"
                @click="resetAvatar"
              >
                恢复默认头像
              </el-button>
            </div>
            <div class="muted small avatar-hint">支持 PNG/JPG/WebP/GIF，≤ 2MB；默认头像按用户名自动生成</div>
          </div>
        </div>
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
            <div class="stat-label">总场次</div>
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
            <div class="stat-label">有效提交</div>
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
      <el-form ref="pwdFormRef" :model="pwdForm" :rules="pwdRules" label-position="top" class="pwd-form">
        <el-form-item label="原密码" prop="old_password">
          <el-input v-model="pwdForm.old_password" type="password" show-password autocomplete="current-password" />
        </el-form-item>
        <el-form-item label="新密码" prop="new_password">
          <el-input v-model="pwdForm.new_password" type="password" show-password autocomplete="new-password" placeholder="8~64 位，含字母和数字" />
        </el-form-item>
        <el-form-item label="确认新密码" prop="confirm_password">
          <el-input v-model="pwdForm.confirm_password" type="password" show-password autocomplete="new-password" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="changing" @click="changePassword">确认修改</el-button>
          <span class="muted small pwd-hint">修改后需重新登录</span>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { RefreshLeft, Upload } from '@element-plus/icons-vue'
import { authApi, userApi } from '@/api'
import UserAvatar from '@/components/UserAvatar.vue'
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
const avatarInputRef = ref()
const uploading = ref(false)
const resetting = ref(false)

const avatarUser = computed(() => ({
  username: profile.value?.username || auth.username,
  avatar_url: profile.value ? profile.value.avatar_url : auth.user?.avatar_url,
}))

const winRateText = computed(() => {
  const rate = Number(stats.value.win_rate || 0)
  return stats.value.total_games ? `${(rate * 100).toFixed(1)}%` : '0%'
})

const pwdRules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 8, max: 64, message: '密码需为 8~64 位', trigger: 'blur' },
    {
      validator: (_r, value, callback) => {
        if (value && !(/[A-Za-z]/.test(value) && /\d/.test(value))) callback(new Error('密码需包含字母和数字'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  confirm_password: [
    { required: true, message: '请确认新密码', trigger: 'blur' },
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
    auth.updateUser({ id: prof.id, username: prof.username, avatar_url: prof.avatar_url })
  } catch (e) {
    ElMessage.error(e.message || '加载失败')
  }
}

function chooseAvatar() {
  avatarInputRef.value?.click()
}

function applyProfile(prof) {
  profile.value = { ...(profile.value || {}), ...prof }
  auth.updateUser({ id: prof.id, username: prof.username, avatar_url: prof.avatar_url })
}

async function onAvatarFileChange(event) {
  const input = event.target
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  const allowed = ['image/png', 'image/jpeg', 'image/webp', 'image/gif']
  if (!allowed.includes(file.type)) {
    ElMessage.warning('仅支持 PNG、JPG、WebP、GIF 图片')
    return
  }
  if (file.size > 2 * 1024 * 1024) {
    ElMessage.warning('图片不能超过 2MB')
    return
  }
  uploading.value = true
  try {
    const formData = new FormData()
    formData.append('avatar', file)
    const data = await userApi.uploadAvatar(formData)
    applyProfile(data)
    ElMessage.success('头像已更新')
  } catch (e) {
    ElMessage.error(e.message || '头像上传失败')
  } finally {
    uploading.value = false
  }
}

async function resetAvatar() {
  if (!profile.value?.avatar_url) return
  resetting.value = true
  try {
    const data = await userApi.resetAvatar()
    applyProfile(data)
    ElMessage.success('已恢复默认头像')
  } catch (e) {
    ElMessage.error(e.message || '操作失败')
  } finally {
    resetting.value = false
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
    ElMessage.success('密码已修改，请重新登录')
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
  grid-template-columns: 1fr 1.65fr;
  gap: 16px;
  margin-bottom: 16px;
  align-items: start;
}

@media (max-width: 880px) {
  .profile-grid {
    grid-template-columns: 1fr;
  }
}

.account-banner {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px;
  margin-bottom: 14px;
  border-radius: var(--radius-md);
  background: linear-gradient(150deg, var(--card-soft), #f6efdf);
  border: 1px solid var(--line);
}

.account-main {
  flex: 1;
  min-width: 0;
}

.account-name {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.05em;
  margin-bottom: 6px;
  color: var(--ink);
}

.avatar-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}

.avatar-hint {
  line-height: 1.5;
}

.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.stat-card {
  background: var(--card-soft);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  padding: 18px 10px 15px;
  text-align: center;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.stat-card:hover {
  border-color: var(--gold-soft);
  box-shadow: var(--shadow-sm);
  transform: translateY(-1px);
}

.stat-num {
  font-size: 27px;
  font-weight: 700;
  font-family: var(--serif);
  color: var(--ink);
  margin-bottom: 4px;
  line-height: 1.25;
  font-variant-numeric: tabular-nums;
}

.stat-card.win .stat-num {
  color: var(--jade);
}

.stat-card.lose .stat-num {
  color: var(--accent);
}

.stat-label {
  font-size: 12px;
  color: var(--ink-soft);
  letter-spacing: 0.04em;
}

.password-panel {
  max-width: 640px;
}

.pwd-form :deep(.el-form-item__label) {
  font-weight: 600;
  color: var(--ink);
  padding-bottom: 4px;
}

.pwd-hint {
  margin-left: 12px;
}

@media (max-width: 520px) {
  .stat-grid {
    grid-template-columns: 1fr 1fr;
  }

  .pwd-hint {
    display: block;
    margin: 8px 0 0;
  }
}
</style>
