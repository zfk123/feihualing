<template>
  <div class="auth-page">
    <div class="auth-card panel">
      <h1 class="auth-title poem-text">注册账号</h1>
      <p class="auth-subtitle">用户名 2~30 位；密码 8~64 位，需包含字母和数字</p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="form.username" placeholder="中文、英文、数字或下划线" autocomplete="username" autofocus />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input v-model="form.password" type="password" show-password placeholder="至少 8 位，含字母和数字" autocomplete="new-password" />
        </el-form-item>
        <el-form-item label="确认密码" prop="confirm_password">
          <el-input v-model="form.confirm_password" type="password" show-password placeholder="请再次输入密码" autocomplete="new-password" @keyup.enter="submit" />
        </el-form-item>
        <el-button type="primary" class="full-btn" size="large" :loading="loading" @click="submit">
          注 册
        </el-button>
      </el-form>
      <div class="auth-switch">
        已有账号？<router-link to="/login">返回登录</router-link>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const formRef = ref()
const loading = ref(false)
const form = reactive({ username: '', password: '', confirm_password: '' })

const rules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 2, max: 30, message: '用户名长度需为 2~30 个字符', trigger: 'blur' },
    { pattern: /^[一-鿿A-Za-z0-9_]+$/, message: '用户名只能包含中文、英文、数字和下划线', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 8, max: 64, message: '密码长度需为 8~64 位', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value && !(/[A-Za-z]/.test(value) && /\d/.test(value))) {
          callback(new Error('密码需同时包含字母和数字'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
  confirm_password: [
    { required: true, message: '请再次输入密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value !== form.password) callback(new Error('两次输入的密码不一致'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    const username = form.username.trim()
    await auth.register({ username, password: form.password, confirm_password: form.confirm_password })
    await auth.login({ username, password: form.password })
    ElMessage.success('注册成功，已自动登录')
    router.push('/')
  } catch (e) {
    ElMessage.error(e.message || '注册失败')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.auth-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
}

.auth-card {
  width: 100%;
  max-width: 420px;
  padding: 32px 30px 24px;
}

.auth-title {
  font-size: 28px;
  margin: 0 0 6px;
  text-align: center;
  color: var(--accent);
  letter-spacing: 0.12em;
}

.auth-subtitle {
  text-align: center;
  color: var(--ink-soft);
  margin: 0 0 22px;
  font-size: 12px;
}

.auth-switch {
  margin-top: 16px;
  text-align: center;
  font-size: 14px;
  color: var(--ink-soft);
}
</style>
