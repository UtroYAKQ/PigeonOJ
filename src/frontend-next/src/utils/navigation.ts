/**
 * 智能返回：优先回退到 SPA 内来源页，无历史（直达 URL / 新标签页）时落固定兜底路径。
 */
import { isNavigationFailure, type NavigationFailure, type Router } from 'vue-router'

interface HistoryStateWithBack {
  back?: string | null
}

export function goBackOrFallback(router: Router, fallback: string): void {
  const state = window.history.state as HistoryStateWithBack | null
  if (state?.back != null) {
    router.back()
  } else {
    void safePush(router, fallback)
  }
}

export async function safePush(router: Router, to: string): Promise<void | NavigationFailure | undefined> {
  try {
    const failure = await router.push(to)
    if (isNavigationFailure(failure)) return failure
  } catch {
    /* ignore duplicate/navigation abort */
  }
}
