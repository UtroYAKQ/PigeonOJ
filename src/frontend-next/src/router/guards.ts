import type { RouteLocationNormalized, Router } from 'vue-router'

import { isSessionAvailable } from '@/api/session'
import { useUserStore } from '@/stores/user'
import { useAppStore } from '@/stores/app'
import { i18n } from '@/i18n'
import { getContest } from '@/api/contests'
import { getTeamContest } from '@/api/teams'
import { message } from '@/utils/feedback'

function translate(key: string): string {
  return (i18n as unknown as { global: { t: (key: string) => string } }).global.t(key)
}

async function isContestSolutionLocked(to: RouteLocationNormalized): Promise<boolean> {
  if (!to.meta.contestGate) return false
  const contestId = String(to.params.cid ?? '')
  if (!contestId) return false
  const teamId = to.params.teamId ? String(to.params.teamId) : ''
  try {
    const contest = teamId ? await getTeamContest(teamId, contestId) : await getContest(contestId)
    return contest.status !== 'finished'
  } catch {
    return false
  }
}


export function setDocumentTitle(meta: { titleKey?: string; title?: string }) {
  const title = meta.titleKey ? translate(String(meta.titleKey)) : meta.title
  const siteName = useAppStore().siteName
  if (meta.titleKey === 'nav.home') {
    document.title = `${siteName} - ${translate('home.pageTitle')}`
    return
  }
  document.title = title ? `${title} · ${siteName}` : siteName
}

export function registerGuards(router: Router) {
  router.beforeEach(async (to) => {
    if (!isSessionAvailable()) return false
    const userStore = useUserStore()
    if (!userStore.initialized) {
      await userStore.init()
    }
    if (!isSessionAvailable()) return false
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
    return isSessionAvailable()
  })

  router.afterEach((to) => {
    setDocumentTitle(to.meta)
  })
  window.addEventListener('pigeonoj:locale-change', () =>
    setDocumentTitle(router.currentRoute.value.meta),
  )
  window.addEventListener('pigeonoj:site-config-change', () =>
    setDocumentTitle(router.currentRoute.value.meta),
  )
}
