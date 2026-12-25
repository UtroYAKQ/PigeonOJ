import { onBeforeUnmount, ref } from 'vue'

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

function seenKey(contestId: string): string {
  return `${SEEN_KEY_PREFIX}.${contestId}`
}

function readSeen(contestId: string): string | null {
  try {
    return window.localStorage.getItem(seenKey(contestId))
  } catch {
    return null
  }
}

/** Both the visible contest overview and the in-contest popup mark the same version. */
export function markContestNoticeSeen(contestId: string, version: string): void {
  try {
    window.localStorage.setItem(seenKey(contestId), version)
  } catch {
    /* ignore quota / privacy mode */
  }
}

interface UseContestNoticeOptions {
  enabled: () => boolean
  contestId: () => string
  fetchDetail: () => Promise<NoticeSource>
}

export function useContestNotice(options: UseContestNoticeOptions) {
  const open = ref(false)
  const content = ref('')
  const updatedAt = ref<string | null>(null)

  let timer: number | null = null
  let disposed = false
  let shownVersion: string | null = null

  function isRunning(detail: NoticeSource): boolean {
    return detail.status === 'running'
  }

  async function check(): Promise<void> {
    if (!options.enabled()) return
    let detail: NoticeSource
    try {
      detail = await options.fetchDetail()
    } catch {
      return
    }
    if (disposed || !isRunning(detail)) return
    const version = contestNoticeVersion(detail.announcement, detail.announcement_updated_at)
    if (!version || version === shownVersion || version === readSeen(options.contestId())) return
    shownVersion = version
    content.value = detail.announcement ?? ''
    updatedAt.value = detail.announcement_updated_at ?? null
    open.value = true
    markContestNoticeSeen(options.contestId(), version)
  }

  function stop(): void {
    if (timer !== null) {
      window.clearInterval(timer)
      timer = null
    }
  }

  function start(): void {
    stop()
    void check()
    timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void check()
    }, POLL_INTERVAL_MS)
  }

  onBeforeUnmount(() => {
    disposed = true
    stop()
  })

  return { open, content, updatedAt, check, start, stop }
}
