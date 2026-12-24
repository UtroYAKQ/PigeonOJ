import { onBeforeUnmount, ref } from 'vue'

import type { ContestDetail } from '@/types'

const POLL_INTERVAL_MS = 15000
const SEEN_KEY_PREFIX = 'pigeonoj.contest-notice-seen'

type NoticeSource = Pick<
  ContestDetail,
  'announcement' | 'announcement_updated_at' | 'status'
>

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

  function seenKey(): string {
    return `${SEEN_KEY_PREFIX}.${options.contestId()}`
  }

  function readSeen(): string | null {
    try {
      return window.localStorage.getItem(seenKey())
    } catch {
      return null
    }
  }

  function writeSeen(version: string): void {
    try {
      window.localStorage.setItem(seenKey(), version)
    } catch {
      /* ignore quota / privacy mode */
    }
  }

  function versionOf(detail: NoticeSource): string | null {
    if (!detail.announcement) return null
    return detail.announcement_updated_at ?? detail.announcement
  }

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
    const version = versionOf(detail)
    if (!version || version === shownVersion || version === readSeen()) return
    shownVersion = version
    content.value = detail.announcement ?? ''
    updatedAt.value = detail.announcement_updated_at ?? null
    open.value = true
    writeSeen(version)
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
