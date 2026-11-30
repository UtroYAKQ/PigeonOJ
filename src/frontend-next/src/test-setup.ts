/**
 * Vitest 全局测试环境垫片（vite.config.ts test.setupFiles）。
 *
 * jsdom 不实现 ResizeObserver；提供 no-op 原生桩，避免依赖它的组件在挂载阶段报错。
 * 同时把 window 上的事件监听函数补挂到 globalThis，兜底仍走全局监听的兼容路径。
 */

class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

const win = globalThis as unknown as Record<string, unknown>

if (typeof win.ResizeObserver !== 'function') {
  win.ResizeObserver = ResizeObserverStub
}

if (typeof window !== 'undefined') {
  const domWindow = window as unknown as Record<string, unknown>
  for (const name of ['removeEventListener', 'addEventListener', 'dispatchEvent'] as const) {
    if (typeof win[name] !== 'function' && typeof domWindow[name] === 'function') {
      win[name] = domWindow[name]
    }
  }
}
