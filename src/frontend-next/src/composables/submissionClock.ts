import type { ContestDetail } from '@/types'

/**
 * Date.now() can jump while a page is open. Use elapsed monotonic time after an
 * authoritative server timestamp; the estimate only schedules requests.
 */
export function submissionClock(elapsed = () => performance.now()) {
  let snapshot = NaN
  let received = 0
  let nextAttempt = 0
  return {
    sync(serverNow?: string) {
      snapshot = serverNow ? Date.parse(serverNow) : NaN
      received = elapsed()
    },
    now() {
      return Number.isFinite(snapshot)
        ? snapshot + Math.max(0, elapsed() - received)
        : Date.now()
    },
    due(estimate: number, ...boundaries: (string | number)[]) {
      if (!Number.isFinite(snapshot) || elapsed() < nextAttempt) return false
      const crossed = boundaries.some((value) => {
        const at = typeof value === 'number' ? value : Date.parse(value)
        return snapshot < at && estimate >= at
      })
      if (crossed) nextAttempt = elapsed() + 3000
      return crossed
    },
  }
}

/** Only resample server permissions; the local clock never grants registration or access. */
export function contestDetailRefreshDue(
  clock: ReturnType<typeof submissionClock>,
  now: number,
  detail: Pick<ContestDetail, 'start_time' | 'end_time' | 'register_start_time' | 'register_end_time' | 'my_registration'>,
  loggedIn: boolean,
): boolean {
  if (loggedIn && detail.my_registration !== 'registered') {
    // ContestPolicy permits registration at the deadline itself.
    const firstClosedMs = Date.parse(detail.register_end_time) + 1
    return clock.due(now, detail.start_time, detail.end_time, detail.register_start_time, firstClosedMs)
  }
  return clock.due(now, detail.start_time, detail.end_time)
}
