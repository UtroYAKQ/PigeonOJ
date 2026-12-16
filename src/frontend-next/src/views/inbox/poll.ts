import { onMounted, onUnmounted, ref } from 'vue'
import { inbox, type Counts } from '@/api/inbox'
import { message } from '@/utils/feedback'

export const counts = ref<Counts>()
let request = 0
export function resetCounts() {
  request++
  counts.value = undefined
}
export async function refreshCounts() {
  const seq = ++request
  try {
    const data = await inbox.counts()
    if (seq === request) counts.value = data
  } catch {
    /* Retry on next tick. */
  }
}
export function failure(e: unknown) {
  if (e instanceof Error) message.error(e.message)
}
export function poll(run: () => Promise<void>, delay: number) {
  let timer: number | undefined
  let busy = false
  async function tick() {
    if (document.hidden || busy) return
    busy = true
    try {
      await run()
    } finally {
      busy = false
    }
  }
  onMounted(() => {
    void tick()
    timer = window.setInterval(tick, delay)
    document.addEventListener('visibilitychange', tick)
    window.addEventListener('focus', tick)
  })
  onUnmounted(() => {
    clearInterval(timer)
    document.removeEventListener('visibilitychange', tick)
    window.removeEventListener('focus', tick)
  })
}
