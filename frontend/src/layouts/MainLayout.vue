<template>
  <div class="app-shell">
    <a href="#main-content" class="skip-link">跳到主要内容</a>
    <header class="app-header">
      <div class="header-inner">
        <router-link to="/" class="brand" aria-label="飞花令首页">
          <BrandLogo />
        </router-link>
        <nav class="nav" aria-label="主导航">
          <router-link to="/lobby">游戏大厅</router-link>
          <router-link to="/poems">诗词库</router-link>
          <router-link to="/mistakes">错题本</router-link>
          <router-link to="/history">游戏记录</router-link>
        </nav>
        <div class="user-area">
          <router-link to="/profile" class="user-profile-link" aria-label="个人中心">
            <UserAvatar :user="auth.user" :size="30" />
            <span class="username">{{ auth.username }}</span>
          </router-link>
          <el-button size="small" :icon="SwitchButton" @click="handleLogout">退出登录</el-button>
        </div>
      </div>
    </header>
    <main id="main-content" class="app-main">
      <router-view />
    </main>
    <AppFooter />
  </div>
</template>

<script setup>
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { SwitchButton } from '@element-plus/icons-vue'
import AppFooter from '@/components/AppFooter.vue'
import BrandLogo from '@/components/BrandLogo.vue'
import UserAvatar from '@/components/UserAvatar.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

onMounted(() => {
  // 兼容旧会话：补齐头像等用户信息
  if (auth.token && auth.user && !Object.prototype.hasOwnProperty.call(auth.user, 'avatar_url')) {
    auth.fetchMe().catch(() => {})
  }
})

async function handleLogout() {
  await auth.logout()
  router.push('/login')
}
</script>
