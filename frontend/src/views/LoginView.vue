<template>
  <div class="auth-page">
    <div class="auth-shell">
      <aside class="auth-aside" aria-label="飞花令简介">
        <div class="aside-brand">
          <img :src="logoUrl" alt="" class="aside-logo" aria-hidden="true" />
          <div>
            <h1 class="aside-brand-title">飞花令</h1>
            <p class="aside-brand-sub">以诗会友 · 在线诗词对战</p>
          </div>
        </div>
        <blockquote class="aside-quote poem-text">
          “飞花令里觅知音，<br />
          一觞一咏亦足以畅叙幽情。”
        </blockquote>
        <ul class="aside-points">
          <li>百余万首诗词题库</li>
          <li>实时对战 / 人机陪练</li>
          <li>错题本与战绩统计</li>
        </ul>
      </aside>

      <div class="auth-card panel">
        <h2 class="auth-title">欢迎回来</h2>
        <p class="auth-subtitle">登录后开始诗词对战</p>
        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
          <el-form-item label="用户名" prop="username">
            <el-input
              v-model="form.username"
              :prefix-icon="User"
              placeholder="请输入用户名"
              autocomplete="username"
              autofocus
            />
          </el-form-item>
          <el-form-item label="密码" prop="password">
            <el-input
              v-model="form.password"
              :prefix-icon="Lock"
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
    </div>
    <AppFooter />
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, User } from '@element-plus/icons-vue'
import AppFooter from '@/components/AppFooter.vue'
import logoUrl from '@/assets/logo.svg'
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
