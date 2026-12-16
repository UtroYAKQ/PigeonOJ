<script setup lang="ts">
import { ref, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ImagePlus, Loader2, Bold, Italic, Code } from '@lucide/vue'
import { message } from '@/utils/feedback'
import { Button } from '@/components/ui/button'
import MessageComposer from './MessageComposer.vue'
import { EditorContent, useEditor } from '@tiptap/vue-3'
import StarterKit from '@tiptap/starter-kit'
import Image from '@tiptap/extension-image'
import Placeholder from '@tiptap/extension-placeholder'
import { Markdown } from 'tiptap-markdown'

import { uploadImage } from '@/api/files'

const props = defineProps<{
  busy: boolean
  disabled?: boolean
  privateMessage?: boolean
  placeholder: string
  label: string
}>()
const emit = defineEmits<{ send: [content: string, images: File[]] }>()
const { t } = useI18n()
const marks = [
  { name: 'bold', icon: Bold, label: 'editor.bold' },
  { name: 'italic', icon: Italic, label: 'editor.italic' },
  { name: 'code', icon: Code, label: 'editor.inlineCode' },
]
const content = ref('')
const drafts = new Map<string, File>()
const IMAGE_ACCEPT = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']
const MAX_IMAGE_BYTES = 5 * 1024 * 1024
const fileInput = ref<HTMLInputElement>()
const uploading = ref(false)

/** 评论编辑器：所见即所得，图片直接内联在文字流中 */
const editor = useEditor({
  content: '',
  editable: !props.disabled,
  extensions: [
    StarterKit.configure({ heading: false, horizontalRule: false, gapcursor: false }),
    (props.privateMessage ? Image.extend({ addInputRules: () => [] }) : Image).configure({
      inline: true,
      allowBase64: false,
    }),
    Placeholder.configure({ placeholder: () => props.placeholder }),
    Markdown.configure({
      html: false,
      breaks: true,
      transformPastedText: false,
      transformCopiedText: false,
    }),
  ],
  editorProps: {
    attributes: { class: 'comment-prose', role: 'textbox', 'aria-multiline': 'true' },
    handleKeyDown(view, event) {
      if (
        !props.privateMessage ||
        event.key !== 'Enter' ||
        event.shiftKey ||
        event.isComposing ||
        view.composing ||
        event.keyCode === 229
      )
        return false
      event.preventDefault()
      submit()
      return true
    },
    // Private drafts accept local files and pasted text only, never remote HTML images.
    transformPastedHTML: (html) => (props.privateMessage ? '' : html),
    handleDrop: (_, event) => {
      if (!props.privateMessage) return false
      event.preventDefault()
      const files = Array.from(event.dataTransfer?.files ?? [])
      if (files.length) void uploadFiles(files)
      return true
    },
  },
  onUpdate: ({ editor: current }) => {
    content.value =
      (current.storage as { markdown?: { getMarkdown(): string } }).markdown?.getMarkdown() ?? ''
  },
})

function imageAlt(name: string): string {
  return name.replace(/[[\]()]/g, '').trim() || 'image'
}

function onPaste(event: ClipboardEvent): void {
  const files = Array.from(event.clipboardData?.files ?? []).filter((file) =>
    IMAGE_ACCEPT.includes(file.type),
  )
  if (!files.length) {
    if (props.privateMessage && event.clipboardData) {
      event.preventDefault()
      event.stopPropagation()
      const text = event.clipboardData.getData('text/plain')
      if (text && !props.busy && !props.disabled) editor.value?.view.pasteText(text)
    }
    return
  }
  event.preventDefault()
  event.stopPropagation()
  void uploadFiles(files)
}

function onEmojiSelect(emoji: string): void {
  editor.value?.chain().focus().insertContent(emoji).run()
}

function pickImage(): void {
  fileInput.value?.click()
}

function onFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (files.length) void uploadFiles(files)
}

async function uploadFiles(files: File[]): Promise<void> {
  if (props.busy || props.disabled || uploading.value) return
  const valid = files.filter((file) => IMAGE_ACCEPT.includes(file.type))
  if (!valid.length) {
    message.error(t('common.imageTypeInvalid'))
    return
  }
  if (props.privateMessage) {
    for (const file of valid) {
      if (file.size > MAX_IMAGE_BYTES) {
        message.error(t('common.imageTooLarge'))
        continue
      }
      if (activeImages().size >= 4) {
        message.warning(t('inbox.tooManyImages'))
        break
      }
      const src = URL.createObjectURL(file)
      drafts.set(src, file)
      editor.value?.chain().focus().setImage({ src, alt: 'image' }).run()
    }
    return
  }
  uploading.value = true
  const tip = message.loading(t('common.imageUploading'))
  try {
    for (const file of valid) {
      if (file.size > MAX_IMAGE_BYTES) {
        message.error(t('common.imageTooLarge'))
        continue
      }
      try {
        const result = await uploadImage(file)
        editor.value
          ?.chain()
          .focus()
          .setImage({ src: result.url, alt: imageAlt(file.name) })
          .run()
      } catch (error) {
        message.error(error instanceof Error ? error.message : t('common.imageUploadFailed'))
      }
    }
  } finally {
    tip.destroy()
    uploading.value = false
  }
}

watch(
  () => props.disabled || props.busy,
  (disabled) => editor.value?.setEditable(!disabled, false),
  { flush: 'sync' },
)

function activeImages() {
  const sources = new Set<string>()
  editor.value?.state.doc.descendants((node) => {
    if (node.type.name === 'image') sources.add(node.attrs.src)
  })
  return sources
}
function release() {
  for (const url of drafts.keys()) URL.revokeObjectURL(url)
  drafts.clear()
}
function clear() {
  content.value = ''
  editor.value?.commands.clearContent(true)
  release()
}
function focus() {
  const current = editor.value
  if (!current) return
  current.view.dom.focus({ preventScroll: true })
  current.commands.setTextSelection(current.state.doc.content.size - 1)
}
function submit() {
  if (props.busy || props.disabled || uploading.value) return
  let body = content.value.trim()
  if (!body) return
  const files: File[] = []
  if (props.privateMessage) {
    for (const src of activeImages()) {
      const file = drafts.get(src)
      if (!file) {
        message.error(t('common.imageUploadFailed'))
        return
      }
      body = body.replaceAll(src, 'attachment:' + files.length)
      files.push(file)
    }
  }
  if (body.length > 2000) {
    message.warning(t('community.comment.tooLong'))
    return
  }
  emit('send', body, files)
}
onBeforeUnmount(release)
defineExpose({ clear, focus })
</script>
<template>
  <MessageComposer
    :busy="busy"
    :disabled="disabled || uploading"
    :empty="!content.trim()"
    :label="label"
    @emoji="onEmojiSelect"
    @send="submit"
  >
    <div class="comment-editor" @paste.capture="onPaste">
      <EditorContent v-if="editor" :editor="editor" />
    </div>
    <template #tools>
      <input
        ref="fileInput"
        type="file"
        multiple
        class="hidden"
        :accept="IMAGE_ACCEPT.join(',')"
        @change="onFileChange"
      />
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        class="size-7"
        :aria-label="t('community.comment.image')"
        :disabled="uploading || disabled || busy"
        @click="pickImage"
      >
        <Loader2 v-if="uploading" class="size-4 animate-spin" />
        <ImagePlus v-else class="size-4" />
      </Button>
      <template v-if="!privateMessage">
        <Button
          v-for="mark in marks"
          :key="mark.name"
          type="button"
          size="icon-sm"
          class="size-7"
          :aria-label="t(mark.label)"
          :aria-pressed="editor?.isActive(mark.name)"
          :variant="editor?.isActive(mark.name) ? 'secondary' : 'ghost'"
          :disabled="disabled || busy"
          @mousedown.prevent
          @click="editor?.chain().focus().toggleMark(mark.name).run()"
        >
          <component :is="mark.icon" class="size-4" />
        </Button>
      </template>
    </template>
  </MessageComposer>
</template>
<style scoped>
.comment-editor :deep(.tiptap) {
  min-height: 64px;
  max-height: 180px;
  overflow-y: auto;
  padding: 8px 12px;
  font-size: 13px;
  line-height: 24px;
  outline: none;
}

.comment-editor :deep(.tiptap p) {
  margin: 0;
}

.comment-editor :deep(.tiptap p + p) {
  margin-top: 4px;
}

.comment-editor :deep(.tiptap img) {
  max-width: 100%;
  max-height: 200px;
  margin: 4px 0;
  border: 1px solid var(--border);
  border-radius: 4px;
  object-fit: contain;
  vertical-align: middle;
}

.comment-editor :deep(.tiptap ul),
.comment-editor :deep(.tiptap ol) {
  margin: 4px 0;
  padding-left: 1.25rem;
}

.comment-editor :deep(.tiptap ul) {
  list-style: disc;
}

.comment-editor :deep(.tiptap ol) {
  list-style: decimal;
}

.comment-editor :deep(.tiptap blockquote) {
  margin: 4px 0;
  border-left: 2px solid var(--border);
  padding-left: 8px;
  color: var(--muted-foreground);
}

.comment-editor :deep(.tiptap pre) {
  margin: 4px 0;
  overflow-x: auto;
  border-radius: 4px;
  background: var(--muted);
  padding: 8px;
  font-size: 12px;
}

.comment-editor :deep(.tiptap code) {
  border-radius: 3px;
  background: var(--muted);
  padding: 0 2px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.comment-editor :deep(.tiptap p.is-editor-empty:first-child::before) {
  content: attr(data-placeholder);
  float: left;
  height: 0;
  color: var(--muted-foreground);
  pointer-events: none;
}
</style>
