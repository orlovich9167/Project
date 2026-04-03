import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'dashboard', component: () => import('./views/DashboardView.vue') },
  { path: '/new/requirements', name: 'requirements', component: () => import('./views/RequirementsView.vue') },
  { path: '/new/passports', name: 'passports', component: () => import('./views/PassportsView.vue') },
  { path: '/report/:id', name: 'report', component: () => import('./views/ReportView.vue'), props: true },
]

export default createRouter({ history: createWebHistory(), routes })