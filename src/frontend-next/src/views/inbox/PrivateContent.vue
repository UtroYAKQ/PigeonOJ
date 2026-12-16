<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { inbox } from '@/api/inbox'
import { renderCommentMarkdown } from '@/utils/markdown'
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog'

const props = defineProps<{ id: string; content: string; count: number; report?: boolean }>()
const emit = defineEmits<{ loaded: [] }>()
const { t } = useI18n()
const host = ref<HTMLElement>()
const html = computed(() => renderCommentMarkdown(props.content, props.count))
const controller = new AbortController()
const urls = new Map<number, Promise<string>>()
const zoom = ref('')
let observer: IntersectionObserver | undefined

async function fetchUrl(index: number) {
  const blob = await inbox.image(props.id, index, !!props.report, controller.signal)
  controller.signal.throwIfAborted()
  return URL.createObjectURL(blob)
}
async function load(img: HTMLImageElement) {
  if (img.dataset.loading) return
  const index = Number(img.dataset.attachment)
  if (!Number.isInteger(index) || index < 0 || index >= props.count) return
  img.dataset.loading = '1'
  try {
    let request = urls.get(index)
    if (!request) {
      request = fetchUrl(index)
      urls.set(index, request)
    }
    const src = await request
    if (controller.signal.aborted) return
    img.onload = () => emit('loaded')
    img.src = src
    img.alt = t('inbox.zoom')
  } catch {
    urls.delete(index)
    img.alt = t('inbox.retryImage')
  } finally {
    delete img.dataset.loading
  }
}
function activate(event: Event) {
  const img = event.target
  if (!(img instanceof HTMLImageElement)) return
  event.preventDefault()
  if (img.src) zoom.value = img.src
  else void load(img)
}
onMounted(() => {
  if (!props.count) return
  if (typeof IntersectionObserver !== 'undefined') {
    observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries)
          if (entry.isIntersecting) {
            observer?.unobserve(entry.target)
            void load(entry.target as HTMLImageElement)
          }
      },
      { rootMargin: '240px' },
    )
  }
  host.value?.querySelectorAll<HTMLImageElement>('img[data-attachment]').forEach((img) => {
    img.tabIndex = 0
    img.setAttribute('role', 'button')
    if (observer) observer.observe(img)
    else void load(img)
  })
})
onBeforeUnmount(() => {
  controller.abort()
  observer?.disconnect()
  for (const request of urls.values())
    void request.then(
      (url) => URL.revokeObjectURL(url),
      () => {},
    )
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
