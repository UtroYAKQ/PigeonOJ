import { onBeforeUnmount } from 'vue'
import { loadRouteLocation, type Router } from 'vue-router'

interface ConnectionInfo {
  saveData?: boolean
  effectiveType?: string
}

/** Speculative imports must not compete with navigation on constrained connections. */
export function canPrefetch(): boolean {
  const connection = (navigator as Navigator & { connection?: ConnectionInfo }).connection
  return navigator.onLine !== false && document.visibilityState === 'visible' &&
    !connection?.saveData &&
    (!connection?.effectiveType || connection.effectiveType === '4g')
}

const INTENT_DELAY_MS = 120

/** Warm only explicitly indicated destinations; cancel unused hover intent and retry failures. */
export function createIntentPrefetch<T>(load: (key: T) => Promise<unknown>) {
  const warmed = new Set<T>()
  let timer: ReturnType<typeof setTimeout> | undefined

  function cancel(): void {
    if (timer !== undefined) clearTimeout(timer)
    timer = undefined
  }

  function warm(key: T): void {
    if (!canPrefetch() || warmed.has(key)) return
    warmed.add(key)
    void Promise.resolve().then(() => load(key)).catch(() => warmed.delete(key))
  }

  function hover(key: T, event: PointerEvent): void {
    cancel()
    if (event.pointerType !== 'mouse' || !canPrefetch() || warmed.has(key)) return
    timer = setTimeout(() => {
      timer = undefined
      warm(key)
    }, INTENT_DELAY_MS)
  }

  function focus(key: T, event: FocusEvent): void {
    if (event.currentTarget instanceof Element && event.currentTarget.matches(':focus-visible')) {
      cancel()
      warm(key)
    }
  }

  return { cancel, warm, hover, focus }
}

export function useRouteIntentPrefetch(router: Router) {
  const prefetch = createIntentPrefetch((path: string) => loadRouteLocation(router.resolve(path)))
  onBeforeUnmount(prefetch.cancel)
  return prefetch
}
