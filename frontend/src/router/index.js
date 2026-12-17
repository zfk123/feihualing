import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import MainLayout from '@/layouts/MainLayout.vue'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { guestOnly: true, title: '登录' },
  },
  {
    path: '/register',
    name: 'register',
    component: () => import('@/views/RegisterView.vue'),
    meta: { guestOnly: true, title: '注册' },
  },
  {
    path: '/',
    component: MainLayout,
    meta: { requiresAuth: true },
    children: [
      { path: '', name: 'home', component: () => import('@/views/HomeView.vue'), meta: { title: '首页' } },
      { path: 'lobby', name: 'lobby', component: () => import('@/views/LobbyView.vue'), meta: { title: '游戏大厅' } },
      { path: 'rooms/create', name: 'create-room', component: () => import('@/views/CreateRoomView.vue'), meta: { title: '创建房间' } },
      { path: 'rooms/:id', name: 'room-waiting', component: () => import('@/views/RoomWaitingView.vue'), meta: { title: '房间等待' } },
      { path: 'games/:id', name: 'game-battle', component: () => import('@/views/GameBattleView.vue'), meta: { title: '对局进行中' } },
      { path: 'games/:id/result', name: 'game-result', component: () => import('@/views/GameResultView.vue'), meta: { title: '对局结果' } },
      { path: 'mistakes', name: 'mistakes', component: () => import('@/views/MistakesView.vue'), meta: { title: '错题本' } },
      { path: 'history', name: 'history', component: () => import('@/views/HistoryView.vue'), meta: { title: '游戏记录' } },
      { path: 'profile', name: 'profile', component: () => import('@/views/ProfileView.vue'), meta: { title: '个人中心' } },
      { path: 'poems', name: 'poems', component: () => import('@/views/PoemLibraryView.vue'), meta: { title: '诗词库' } },
      { path: 'poems/mine', name: 'my-poems', component: () => import('@/views/MyPoemsView.vue'), meta: { title: '我的诗词' } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (to.matched.some((r) => r.meta.requiresAuth) && !auth.isLoggedIn) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (to.meta.guestOnly && auth.isLoggedIn) {
    return { path: '/' }
  }
  if (to.meta.title) {
    document.title = `${to.meta.title} · 飞花令`
  }
  return true
})

export default router
