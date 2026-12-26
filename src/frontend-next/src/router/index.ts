import { createRouter, createWebHistory } from 'vue-router'

import { frontRoutes } from './routes/front'
import { adminRoutes } from './routes/admin'
import { userRoutes } from './routes/user'
import { publicRoutes } from './routes/public'
import { registerGuards, setRouteDocumentTitle } from './guards'

export const layoutChildren = [...frontRoutes, ...adminRoutes, ...userRoutes]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    {
      path: '/',
      component: () => import('@/layout/AppLayout.vue'),
      children: layoutChildren,
    },
    ...publicRoutes,
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

registerGuards(router)

router.onError((error, to) => {
  const msg = error instanceof Error ? error.message : String(error)
  if (/loading chunk|Failed to fetch dynamically imported module|Importing a module script failed/i.test(msg)) {
    window.location.assign(to.fullPath)
  }
})

export function refreshDocumentTitle() {
  setRouteDocumentTitle(router.currentRoute.value)
}

export default router
