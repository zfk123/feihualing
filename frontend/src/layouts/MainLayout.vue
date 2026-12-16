<template>
  <div class="app-shell">
    <header class="app-header">
      <div class="header-inner">
        <router-link to="/" class="brand">飞花令</router-link>
        <nav class="nav" aria-label="主导航">
          <router-link to="/lobby">游戏大厅</router-link>
          <router-link to="/rooms/create">创建房间</router-link>
          <router-link to="/poems">诗词库</router-link>
          <router-link to="/mistakes">错题本</router-link>
          <router-link to="/history">游戏记录</router-link>
          <router-link to="/profile">个人中心</router-link>
        </nav>
        <div class="user-area">
          <span class="username">{{ auth.username }}</span>
          <el-button size="small" @click="handleLogout">退出登录</el-button>
        </div>
      </div>
    </header>
    <main class="app-main">
      <router-view />
    </main>
    <footer class="app-footer">
      飞花令 · 以诗会友 —— 诗句数据来自 chinese-poetry 公开数据集（未经学术校勘，仅供参考）
    </footer>
  </div>
</template>

<script setup>
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

async function handleLogout() {
  await auth.logout()
  router.push('/login')
}
</script>
