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
    due(estimate: number, ...boundaries: string[]) {
      if (!Number.isFinite(snapshot) || elapsed() < nextAttempt) return false
      const crossed = boundaries.some((value) => {
        const at = Date.parse(value)
        return snapshot < at && estimate >= at
      })
      if (crossed) nextAttempt = elapsed() + 3000
      return crossed
    },
  }
}
