import { expect, it, vi } from 'vitest'
import { createApp, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { getSubmission } from '@/api/judge'
import { buildNavigationCrumbs } from '@/router/navigationCrumbs'
import { frontRoutes } from '@/router/routes/front'
import { publicRoutes } from '@/router/routes/public'
import SubmissionView from './SubmissionView.vue'

vi.mock('@/api/judge', () => ({
  getSubmission: vi.fn(),
  getSubmissionStatus: vi.fn(),
}))
vi.mock('@/components/submission/SubmissionResultPage.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/composables/useSubmissionPolling', () => ({
  useSubmissionPolling: (fetch: () => Promise<unknown>) => ({
    submission: ref(null), loading: ref(false), pollingStopped: ref(false),
    load: fetch, refreshNow: vi.fn(),
  }),
}))

it.each([
  ['/verify/example-token/submissions/s', 'example-token'],
  ['/problems/p/submissions/s', undefined],
  ['/problems/p/submissions/s?invite_token=ignored', undefined],
])('sends the invite only in the authenticated invite result route: %s', async (path, token) => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', children: frontRoutes }, ...publicRoutes],
  })
  await router.push(path)
  if (token) {
    const route = router.currentRoute.value
    expect(route.name).toBe('verify-invite-submission')
    expect(route.meta.requiresAuth).toBe(true)
    expect(buildNavigationCrumbs(route, (key) => key)).toContainEqual(expect.objectContaining({
      label: 'problems.verify.title', to: `/verify/${token}`,
    }))
  }
  const host = document.createElement('div')
  const app = createApp(SubmissionView)
  app.use(router)
  app.mount(host)
  try {
    expect(getSubmission).toHaveBeenLastCalledWith('s', token)
  } finally {
    app.unmount()
  }
})
