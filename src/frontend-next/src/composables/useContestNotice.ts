import { nextTick, onBeforeUnmount, ref } from 'vue'

import type { ContestDetail } from '@/types'

const POLL_INTERVAL_MS = 15000
const SEEN_KEY_PREFIX = 'pigeonoj.contest-notice-seen'

type NoticeSource = Pick<
  ContestDetail,
  'announcement' | 'announcement_updated_at' | 'status'
>

export function contestNoticeVersion(source?: string | null, updatedAt?: string | null): string | null {
  return source?.trim() ? updatedAt ?? source : null
}

/** Version-specific keys prevent two tabs seeing different versions from
 * overwriting each other's read markers. Old unscoped keys cannot safely be
 * attributed to an account and are deliberately not migrated. */
function seenKey(accountId: string, contestId: string, version: string): string {
  // A legacy server can use the full Markdown body as the version. Keep the
  // key small; compare the original version value, not just the hash.
  let hash = 2166136261
  for (let i = 0; i < version.length; i++) hash = Math.imul(hash ^ version.charCodeAt(i), 16777619)
  return `${SEEN_KEY_PREFIX}.${encodeURIComponent(accountId)}.${encodeURIComponent(contestId)}.${version.length}-${hash >>> 0}`
}

function readSeen(accountId: string, contestId: string, version: string): boolean {
  try {
    return window.localStorage.getItem(seenKey(accountId, contestId, version)) === version
  } catch {
    return false
  }
}

/** Both the visible contest overview and the in-contest popup mark the same account/version. */
export function markContestNoticeSeen(accountId: string, contestId: string, version: string): void {
  try {
    window.localStorage.setItem(seenKey(accountId, contestId, version), version)
  } catch {
    /* ignore quota / privacy mode */
  }
}

function foreground(): boolean {
  return document.visibilityState === 'visible' && document.hasFocus()
}

interface UseContestNoticeOptions {
  enabled: () => boolean
  contestId: () => string
  accountId: () => string | undefined
  fetchDetail: () => Promise<NoticeSource>
}

export function useContestNotice(options: UseContestNoticeOptions) {
  const open = ref(false)
  const content = ref('')
  const updatedAt = ref<string | null>(null)

  let timer: number | null = null
  let disposed = false
  let shownKey: string | null = null
  let busy = false

  function isRunning(detail: NoticeSource): boolean {
    return detail.status === 'running'
  }

  async function check(): Promise<void> {
    const account = options.accountId()
    const contest = options.contestId()
    if (!account || !options.enabled() || !foreground() || busy || disposed) return
    busy = true
    try {
      let detail: NoticeSource
      try {
        detail = await options.fetchDetail()
      } catch {
        return
      }
      if (disposed || !foreground() || !options.enabled() ||
          account !== options.accountId() || contest !== options.contestId() ||
          !isRunning(detail)) return
      const version = contestNoticeVersion(detail.announcement, detail.announcement_updated_at)
      if (!version) return
      const key = seenKey(account, contest, version)
      if (key === shownKey || readSeen(account, contest, version)) return
      content.value = detail.announcement ?? ''
      updatedAt.value = detail.announcement_updated_at ?? null
      open.value = true
      // Visibility/account can change while the dialog mounts. Do not consume
      // a notification that was never shown to this active tab.
      await nextTick()
      if (disposed || !foreground() || !open.value || account !== options.accountId() ||
          contest !== options.contestId() || readSeen(account, contest, version)) {
        open.value = false
        return
      }
      shownKey = key
      markContestNoticeSeen(account, contest, version)
    } finally {
      busy = false
    }
  }

  function onForeground(): void {
    if (foreground()) void check()
  }

  function stop(): void {
    if (timer !== null) {
      window.clearInterval(timer)
      timer = null
    }
    document.removeEventListener('visibilitychange', onForeground)
    window.removeEventListener('focus', onForeground)
  }

  function start(): void {
    stop()
    onForeground()
    timer = window.setInterval(onForeground, POLL_INTERVAL_MS)
    document.addEventListener('visibilitychange', onForeground)
    window.addEventListener('focus', onForeground)
  }

  onBeforeUnmount(() => {
    disposed = true
    stop()
  })

  return { open, content, updatedAt, check, start, stop }
}
