import type { RouteLocationNormalized, Router } from 'vue-router'

import { useUserStore } from '@/stores/user'
import { useAppStore } from '@/stores/app'
import { i18n } from '@/i18n'
import { getContest } from '@/api/contests'
import { getTeamContest } from '@/api/teams'
import { message } from '@/utils/feedback'
import { routeLoading } from './state'

function translate(key: string): string {
  return (i18n as unknown as { global: { t: (key: string) => string } }).global.t(key)
}

const contestGateCache = new Map<string, { until: number; locked: boolean }>()

async function isContestSolutionLocked(to: RouteLocationNormalized): Promise<boolean> {
  if (!to.meta.contestGate) return false
  const contestId = String(to.params.cid ?? '')
  if (!contestId) return false
  const teamId = to.params.teamId ? String(to.params.teamId) : ''
  const key = `${teamId}:${contestId}`
  const now = Date.now()
  const cached = contestGateCache.get(key)
  if (cached && cached.until > now) return cached.locked
  try {
    const contest = teamId ? await getTeamContest(teamId, contestId) : await getContest(contestId)
    const locked = contest.status !== 'finished' && Date.parse(contest.end_time) > now
    contestGateCache.set(key, { until: now + (locked ? 15000 : 60000), locked })
    return locked
  } catch {
    return false
  }
}


export function setDocumentTitle(meta: { titleKey?: string; title?: string }) {
  const title = meta.titleKey ? translate(String(meta.titleKey)) : meta.title
  const siteName = useAppStore().siteName
  document.title = title ? `${title} · ${siteName}` : siteName
}

export function registerGuards(router: Router) {
  router.beforeEach(async (to, from) => {
    if (to.fullPath !== from.fullPath) routeLoading.value = true
    const userStore = useUserStore()
    if (!userStore.initialized) {
      await userStore.init()
    }
    if (to.meta.public) return true
    if (to.meta.requiresAuth && !userStore.isLoggedIn) {
      return { path: '/login', query: { redirect: to.fullPath } }
    }
    if (to.meta.roles && to.meta.roles.length > 0 && !userStore.hasAnyRole(to.meta.roles)) {
      return { path: '/', query: { denied: '1' } }
    }
    if (await isContestSolutionLocked(to)) {
      message.warning(translate('problems.solutions.contestLocked'))
      return to.path.replace(/\/solutions(?:\/.*)?$/, '')
    }
    return true
  })

  router.afterEach((to) => {
    routeLoading.value = false
    setDocumentTitle(to.meta)
  })
  router.onError(() => {
    routeLoading.value = false
  })
  window.addEventListener('pigeonoj:locale-change', () =>
    setDocumentTitle(router.currentRoute.value.meta),
  )
  window.addEventListener('pigeonoj:site-config-change', () =>
    setDocumentTitle(router.currentRoute.value.meta),
  )
}
