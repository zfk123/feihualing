<template>
  <div class="auth-page">
    <div class="auth-card panel">
      <h1 class="auth-title poem-text">飞花令</h1>
      <p class="auth-subtitle">以诗会友 · 在线诗词对战</p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="form.username" placeholder="请输入用户名" autocomplete="username" autofocus />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            placeholder="请输入密码"
            autocomplete="current-password"
            @keyup.enter="submit"
          />
        </el-form-item>
        <el-button type="primary" class="full-btn" size="large" :loading="loading" @click="submit">
          登 录
        </el-button>
      </el-form>
      <div class="auth-switch">
        还没有账号？<router-link to="/register">立即注册</router-link>
      </div>
    </div>
    <p class="auth-foot muted">轮流吟出含令字的真实古诗词句，以诗会友</p>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const formRef = ref()
const loading = ref(false)
const form = reactive({ username: '', password: '' })
const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    await auth.login({ username: form.username.trim(), password: form.password })
    ElMessage.success(`欢迎回来，${auth.username}`)
    router.push(typeof route.query.redirect === 'string' ? route.query.redirect : '/')
  } catch (e) {
    ElMessage.error(e.message || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.auth-page {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 24px;
}

.auth-card {
  width: 100%;
  max-width: 400px;
  padding: 34px 30px 26px;
}

.auth-title {
  font-size: 40px;
  margin: 0 0 6px;
  text-align: center;
  color: var(--accent);
  letter-spacing: 0.22em;
}

.auth-subtitle {
  text-align: center;
  color: var(--ink-soft);
  margin: 0 0 26px;
  font-size: 13px;
  letter-spacing: 0.12em;
}

.auth-switch {
  margin-top: 16px;
  text-align: center;
  font-size: 14px;
  color: var(--ink-soft);
}

.auth-foot {
  margin-top: 18px;
  font-size: 12px;
  letter-spacing: 0.08em;
}
</style>
