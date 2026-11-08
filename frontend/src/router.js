import { createRouter, createWebHistory } from 'vue-router'
import { session, loadSession, can } from './api'

const routes = [
  { path: '/login', component: () => import('./views/LoginView.vue'), meta: { public: true } },
  { path: '/', component: () => import('./views/DashboardView.vue') },
  { path: '/membres', component: () => import('./views/MembersView.vue') },
  { path: '/membres/:id', component: () => import('./views/MemberDetailView.vue') },
  { path: '/secteurs', component: () => import('./views/SectorsView.vue') },
  { path: '/caisses', component: () => import('./views/FundsView.vue') },
  { path: '/caisses/:id', component: () => import('./views/FundDetailView.vue') },
  { path: '/versements', component: () => import('./views/VersementsView.vue'), meta: { perm: 'payments.write' } },
  { path: '/rapports', component: () => import('./views/ReportsView.vue') },
  { path: '/utilisateurs', component: () => import('./views/UsersView.vue'), meta: { perm: 'users.manage' } },
  { path: '/parametres', component: () => import('./views/SettingsView.vue'), meta: { perm: 'settings.manage' } },
  { path: '/sauvegardes', component: () => import('./views/BackupsView.vue'), meta: { perm: 'backups.manage' } },
]
const router = createRouter({ history: createWebHistory(), routes })
let loaded = false
router.beforeEach(async (to) => {
  if (!loaded) { loaded = true; await loadSession() }
  if (!to.meta.public && !session.user) return '/login'
  if (to.meta.perm && !can(to.meta.perm)) return '/'
})
export default router
