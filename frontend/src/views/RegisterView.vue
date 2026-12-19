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
          “花径不曾缘客扫，<br />
          蓬门今始为君开。”
        </blockquote>
        <ul class="aside-points">
          <li>实时双人对战</li>
          <li>人机陪练与自定义令字</li>
          <li>诗词投稿与错题回顾</li>
        </ul>
      </aside>

      <div class="auth-card panel">
        <h2 class="auth-title">注册账号</h2>
        <p class="auth-subtitle">用户名 2~30 位，密码 8~64 位且含字母和数字</p>
        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
          <el-form-item label="用户名" prop="username">
            <el-input
              v-model="form.username"
              :prefix-icon="User"
              placeholder="中文、英文、数字或下划线"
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
              placeholder="至少 8 位，含字母和数字"
              autocomplete="new-password"
            />
          </el-form-item>
          <el-form-item label="确认密码" prop="confirm_password">
            <el-input
              v-model="form.confirm_password"
              :prefix-icon="Lock"
              type="password"
              show-password
              placeholder="请再次输入密码"
              autocomplete="new-password"
              @keyup.enter="submit"
            />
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
    <AppFooter />
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, User } from '@element-plus/icons-vue'
import AppFooter from '@/components/AppFooter.vue'
import logoUrl from '@/assets/logo.svg'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const formRef = ref()
const loading = ref(false)
const form = reactive({ username: '', password: '', confirm_password: '' })

const rules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 2, max: 30, message: '用户名需为 2~30 个字符', trigger: 'blur' },
    { pattern: /^[一-鿿A-Za-z0-9_]+$/, message: '用户名仅限中文、英文、数字和下划线', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 8, max: 64, message: '密码需为 8~64 位', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value && !(/[A-Za-z]/.test(value) && /\d/.test(value))) {
          callback(new Error('密码需包含字母和数字'))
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
    ElMessage.success('注册成功')
    router.push('/')
  } catch (e) {
    ElMessage.error(e.message || '注册失败')
  } finally {
    loading.value = false
  }
}
</script>
