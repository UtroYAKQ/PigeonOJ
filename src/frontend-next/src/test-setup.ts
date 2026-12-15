/// <reference types="vitest/jsdom" />
/**
 * Vitest 全局测试环境垫片（vite.config.ts test.setupFiles）。
 *
 * jsdom 不实现 ResizeObserver；naive-ui 会退到 @juggle/resize-observer 的
 * MutationObserver polyfill，其 Scheduler.stop 在卸载阶段引用的全局
 * removeEventListener 缺失会抛 TypeError 污染测试输出（用例本身通过）。
 * 这里提供 no-op 原生桩，令 polyfill 完全不启动；补挂全局监听函数兜底其余路径。
 */

class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

const win = globalThis as unknown as Record<string, unknown>

// Node 的同名 Web Storage 全局可能没有配置存储文件。测试统一使用当前 jsdom 的隔离存储。
if (typeof jsdom !== 'undefined') {
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: jsdom.window.localStorage,
  })
}

/**
 * Shiki 的 Oniguruma wasm 内联模块在加载期调用 Blob.stream() 解压；
 * jsdom 的 Blob 没有 stream()，用异步分块补齐（保留 jsdom Blob 供 FormData 用）。
 */
const blobProto = (win.Blob as { prototype?: { stream?: unknown } } | undefined)?.prototype
if (blobProto && typeof blobProto.stream !== 'function') {
  const blob = win.Blob as typeof Blob
  blob.prototype.stream = function (this: Blob): ReadableStream<Uint8Array<ArrayBuffer>> {
    const buffer = this.arrayBuffer()
    return new ReadableStream<Uint8Array<ArrayBuffer>>({
      async start(controller) {
        try {
          controller.enqueue(new Uint8Array(await buffer))
          controller.close()
        } catch (error) {
          controller.error(error)
        }
      },
    })
  }
}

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
