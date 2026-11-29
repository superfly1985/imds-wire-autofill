import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { public: true } },
    {
      path: '/',
      component: () => import('@/layouts/AdminLayout.vue'),
      children: [
        { path: '', redirect: '/modules' },
        { path: 'modules', name: 'modules', component: () => import('@/views/ModulesView.vue'), meta: { title: 'menu.modules' } },
        { path: 'parts', name: 'parts', component: () => import('@/views/PartsView.vue'), meta: { title: 'menu.parts' } },
        { path: 'mail', name: 'mail', component: () => import('@/views/MailView.vue'), meta: { title: 'menu.mail' } },
        { path: 'stats', name: 'stats', component: () => import('@/views/StatsView.vue'), meta: { title: 'menu.stats' } },
        { path: 'users', name: 'users', component: () => import('@/views/UsersView.vue'), meta: { title: 'menu.users', admin: true } },
        { path: 'apikeys', name: 'apikeys', component: () => import('@/views/ApiKeysView.vue'), meta: { title: 'menu.apikeys', admin: true } },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/modules' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.loaded) await auth.fetchMe()
  if (to.meta.public) {
    // 已登录访问登录页 → 直达模块管理
    if (auth.user && to.name === 'login') return { path: '/modules' }
    return true
  }
  if (!auth.user) return { path: '/login', query: { return_to: to.fullPath } }
  if (to.meta.admin && !auth.user.is_admin) return { path: '/modules' }
  return true
})

export default router
