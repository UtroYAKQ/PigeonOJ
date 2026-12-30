import { ref } from 'vue'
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
export { useVisiblePolling as poll } from '@/composables/useVisiblePolling'
