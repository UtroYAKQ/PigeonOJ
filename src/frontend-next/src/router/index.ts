import { createRouter, createWebHistory } from 'vue-router'

import { frontRoutes } from './routes/front'
import { adminRoutes } from './routes/admin'
import { userRoutes } from './routes/user'
import { publicRoutes } from './routes/public'
import { registerGuards, setDocumentTitle } from './guards'
import { routeLoading } from './state'

export const layoutChildren = [...frontRoutes, ...adminRoutes, ...userRoutes]
export { routeLoading }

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
  routeLoading.value = false
  const msg = error instanceof Error ? error.message : String(error)
  if (/loading chunk|Failed to fetch dynamically imported module|Importing a module script failed/i.test(msg)) {
    window.location.assign(to.fullPath)
  }
})

export function refreshDocumentTitle() {
  setDocumentTitle(router.currentRoute.value.meta)
}

export function warmRouteChunks() {
  const run = () => {
    void import('@/views/problems/ProblemListView.vue')
    void import('@/views/problems/ProblemDetailView.vue')
    void import('@/views/problems/ProblemSubmissionDetailView.vue')
    void import('@/views/contests/ContestListView.vue')
    void import('@/views/contests/ContestDetailView.vue')
    void import('@/views/problemsets/ProblemSetListView.vue')
    void import('@/views/problemsets/ProblemSetDetailView.vue')
    void import('@/views/community/PlazaView.vue')
    void import('@/views/user/ProfileView.vue')
    void import('@/components/common/CodeEditorImpl.vue')
  }
  if (typeof window !== 'undefined' && 'requestIdleCallback' in window) {
    ;(window as Window & { requestIdleCallback: (cb: () => void, opts?: { timeout: number }) => void }).requestIdleCallback(run, { timeout: 3000 })
  } else {
    globalThis.setTimeout(run, 1200)
  }
}

export default router
