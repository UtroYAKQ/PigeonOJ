import { onMounted, onUnmounted } from 'vue'

export function useVisiblePolling(run: () => Promise<void>, delay: number) {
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
