<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { inbox } from '@/api/inbox'
import { captureSession, requireCurrentSession, SessionChangedError } from '@/api/session'
import { renderCommentMarkdown } from '@/utils/markdown'
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog'

const props = defineProps<{ id: string; content: string; count: number }>()
const emit = defineEmits<{ loaded: [] }>()
const { t } = useI18n()
const host = ref<HTMLElement>()
const html = computed(() => renderCommentMarkdown(props.content, props.count))
const zoom = ref('')
const retryDelays = [700, 2000]

interface ImageBatch {
  id: string
  session: ReturnType<typeof captureSession>
  controller: AbortController
  urls: Map<number, Promise<string>>
  allocated: Set<string>
  visible: Set<HTMLImageElement>
  loading: Set<HTMLImageElement>
  failed: Set<HTMLImageElement>
  observer?: IntersectionObserver
}
let batch: ImageBatch | undefined

function transient(error: unknown): boolean {
  if (
    error instanceof SessionChangedError ||
    (error instanceof Error && error.name === 'AbortError')
  )
    return false
  const status = (error as { httpStatus?: number } | null)?.httpStatus
  // Network errors, timeouts, rate limits and server errors may recover. An
  // authorization or missing-attachment error must not cause retry traffic.
  return status === undefined || status === 408 || status === 429 || status >= 500
}

function delay(ms: number, signal: AbortSignal): Promise<void> {
  signal.throwIfAborted()
  return new Promise((resolve, reject) => {
    const abort = () => {
      clearTimeout(timer)
      reject(signal.reason)
    }
    const timer = window.setTimeout(() => {
      signal.removeEventListener('abort', abort)
      resolve()
    }, ms)
    signal.addEventListener('abort', abort, { once: true })
  })
}

async function fetchUrl(current: ImageBatch, index: number): Promise<string> {
  const signal = current.controller.signal
  for (let attempt = 0; ; attempt++) {
    signal.throwIfAborted()
    requireCurrentSession(current.session)
    try {
      const blob = await inbox.image(current.id, index, signal)
      signal.throwIfAborted()
      requireCurrentSession(current.session)
      const src = URL.createObjectURL(blob)
      current.allocated.add(src)
      return src
    } catch (error) {
      if (signal.aborted || !transient(error) || attempt >= retryDelays.length) throw error
      await delay(retryDelays[attempt]!, signal)
    }
  }
}

function isActive(current: ImageBatch, img: HTMLImageElement): boolean {
  return (
    batch === current && !current.controller.signal.aborted && Boolean(host.value?.contains(img))
  )
}

async function load(img: HTMLImageElement, current = batch) {
  if (!current || !isActive(current, img) || current.loading.has(img) || img.hasAttribute('src'))
    return
  const index = Number(img.dataset.attachment)
  if (!Number.isInteger(index) || index < 0 || index >= props.count) return
  current.loading.add(img)
  current.failed.delete(img)
  let request = current.urls.get(index)
  if (!request) {
    request = fetchUrl(current, index)
    current.urls.set(index, request)
  }
  try {
    const src = await request
    if (!isActive(current, img)) return
    requireCurrentSession(current.session)
    img.onload = () => {
      if (!isActive(current, img)) return
      current.observer?.unobserve(img)
      current.visible.delete(img)
      current.failed.delete(img)
      emit('loaded')
    }
    img.onerror = () => {
      if (!isActive(current, img)) return
      if (current.urls.get(index) === request) current.urls.delete(index)
      img.onerror = null
      img.onload = null
      img.removeAttribute('src')
      img.alt = t('inbox.retryImage')
      // Invalid image bytes are not a transient network failure. Allow manual retry.
      current.observer?.unobserve(img)
      current.visible.delete(img)
    }
    img.alt = t('inbox.zoom')
    img.src = src
  } catch (error) {
    if (current.urls.get(index) === request) current.urls.delete(index)
    if (!isActive(current, img)) return
    img.alt = t('inbox.retryImage')
    if (transient(error)) current.failed.add(img)
    else {
      current.observer?.unobserve(img)
      current.visible.delete(img)
    }
  } finally {
    current.loading.delete(img)
  }
}
function activate(event: Event) {
  const img = event.target
  if (!(img instanceof HTMLImageElement) || img.dataset.attachment === undefined) return
  event.preventDefault()
  if (img.hasAttribute('src')) zoom.value = img.src
  else void load(img)
}

function disposeImages() {
  const previous = batch
  batch = undefined
  zoom.value = ''
  if (!previous) return
  previous.observer?.disconnect()
  previous.controller.abort()
  for (const url of previous.allocated) URL.revokeObjectURL(url)
}

function observeImages() {
  disposeImages()
  if (!host.value || !props.count) return
  let session: ReturnType<typeof captureSession>
  try {
    session = captureSession()
  } catch {
    return
  }
  const current: ImageBatch = {
    id: props.id,
    session,
    controller: new AbortController(),
    urls: new Map(),
    allocated: new Set(),
    visible: new Set(),
    loading: new Set(),
    failed: new Set(),
  }
  batch = current
  if (typeof IntersectionObserver !== 'undefined') {
    current.observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const img = entry.target as HTMLImageElement
          if (!isActive(current, img)) continue
          if (entry.isIntersecting) {
            current.visible.add(img)
            void load(img, current)
          } else current.visible.delete(img)
        }
      },
      { rootMargin: '240px' },
    )
  }
  host.value.querySelectorAll<HTMLImageElement>('img[data-attachment]').forEach((img) => {
    img.onload = null
    img.onerror = null
    img.removeAttribute('src')
    img.alt = '🖼️'
    img.tabIndex = 0
    img.setAttribute('role', 'button')
    if (current.observer) current.observer.observe(img)
    else {
      current.visible.add(img)
      void load(img, current)
    }
  })
}

function onOnline() {
  const current = batch
  if (!current) return
  for (const img of current.failed) {
    if (current.visible.has(img)) void load(img, current)
  }
}

onMounted(() => {
  observeImages()
  window.addEventListener('online', onOnline)
})
// v-html replaces attachment elements when message content changes. Observe
// the actual new nodes, cancel old requests and never reuse another message's URL.
watch([() => props.id, () => props.count, html], observeImages, { flush: 'post' })
onBeforeUnmount(() => {
  window.removeEventListener('online', onOnline)
  disposeImages()
})
</script>
<template>
  <div
    ref="host"
    class="letter-body"
    @click="activate"
    @keydown.enter="activate"
    @keydown.space="activate"
    v-html="html"
  />
  <Dialog v-if="zoom" :open="true" @update:open="zoom = ''">
    <DialogContent class="w-fit max-w-[94vw] sm:max-w-[94vw]">
      <DialogTitle class="sr-only">{{ t('inbox.zoom') }}</DialogTitle>
      <DialogDescription class="sr-only">{{ t('inbox.imagePreview') }}</DialogDescription>
      <img
        :src="zoom"
        :alt="t('inbox.imagePreview')"
        class="max-h-[82dvh] max-w-full object-contain"
      />
    </DialogContent>
  </Dialog>
</template>
<style scoped>
.letter-body :deep(img) {
  display: inline-block;
  max-width: min(100%, 22rem);
  max-height: 16rem;
  min-height: 2rem;
  cursor: zoom-in;
  border-radius: 6px;
  vertical-align: middle;
}
.letter-body :deep(img:not([src])) {
  min-width: 2rem;
}
.letter-body :deep(a) {
  text-decoration: underline;
}
.letter-body :deep(pre) {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: var(--muted);
  color: var(--foreground);
  padding: 0.5rem;
  border-radius: 6px;
}
.letter-body :deep(ul) {
  list-style: disc;
  padding-left: 1.25rem;
}
.letter-body :deep(ol) {
  list-style: decimal;
  padding-left: 1.25rem;
}
.letter-body :deep(blockquote) {
  border-left: 2px solid;
  padding-left: 0.5rem;
}
.letter-body :deep(p + p) {
  margin-top: 0.25rem;
}
</style>
