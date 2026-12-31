<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { Editor, EditorContent } from '@tiptap/vue-3'
import { canRoundTripMarkdown, editorMarkdown, hasRawMarkdownHtml, indentTiptapParagraphs, markdownTiptapExtensions } from './markdownTiptap'
import { useI18n } from 'vue-i18n'
import {
  Bold,
  Code,
  Code2,
  Eye,
  Heading2,
  ImagePlus,
  Italic,
  Link as LinkIcon,
  List,
  ListIndentIncrease,
  ListOrdered,
  Pencil,
  Quote,
  Sigma,
  FileCode,
  Table2,
} from '@lucide/vue'

import MarkdownView from '@/components/common/MarkdownView.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { TooltipHint } from '@/components/ui/tooltip'
import { uploadImage } from '@/api/files'
import { message } from '@/utils/feedback'
import { firstLineIndent } from '@/utils/markdownIndent'

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    minHeight?: string
    /** 可选固定的内容区高度：编辑和预览均在区内滚动，fill 模式优先。 */
    fixedHeight?: string
    compact?: boolean
    fill?: boolean
    ariaLabel?: string
    /** 题面等受管内容开启；社区用户内容保持 false */
    enableHtml?: boolean
  }>(),
  { placeholder: '', minHeight: '240px', compact: false, enableHtml: false },
)

const emit = defineEmits<{ 'update:modelValue': [string] }>()
const { t } = useI18n()

type EditMode = 'visual' | 'write'
const tab = ref<EditMode | 'preview'>('visual')
const lastEditMode = ref<EditMode>('visual')
const visualEditor = shallowRef<Editor>()
const linkOpen = ref(false)
const linkUrl = ref('')
const codeLanguage = ref<string | null>(null)
let lastSource = ''
let originalSource = ''
let canonicalSource = ''
let loadingVisual = false
let destroyed = false
const visualUnavailable = ref(false)

function updateVisual(source: string): boolean {
  const editor = visualEditor.value
  if (!editor || hasRawMarkdownHtml(source)) return false
  loadingVisual = true
  try {
    editor.commands.setContent(source, false, { preserveWhitespace: true })
    const canonical = editorMarkdown(editor)
    if (!canRoundTripMarkdown(source, canonical, props.enableHtml)) return false
    originalSource = source
    canonicalSource = canonical
    lastSource = source
    return true
  } catch {
    return false
  } finally {
    loadingVisual = false
  }
}

function enterVisual(): void {
  if (tab.value !== 'visual' && !updateVisual(value.value)) {
    visualUnavailable.value = true
    tab.value = lastEditMode.value = 'write'
    message.error(t('editor.visualUnavailable'))
    return
  }
  visualUnavailable.value = false
  tab.value = lastEditMode.value = 'visual'
}

function toggleEditor(): void {
  linkOpen.value = false
  if (tab.value === 'visual') {
    tab.value = lastEditMode.value = 'write'
  } else {
    enterVisual()
  }
}

function togglePreview(): void {
  linkOpen.value = false
  if (tab.value === 'preview') {
    tab.value = lastEditMode.value
    if (tab.value === 'visual' && lastSource !== value.value && !updateVisual(value.value)) {
      tab.value = lastEditMode.value = 'write'
      visualUnavailable.value = true
    }
  } else {
    lastEditMode.value = tab.value
    tab.value = 'preview'
  }
}

onMounted(() => {
  visualEditor.value = new Editor({
    content: '',
    extensions: markdownTiptapExtensions(() => props.placeholder),
    editorProps: {
      attributes: {
        class: 'markdown tiptap-document',
        role: 'textbox',
        'aria-multiline': 'true',
        'aria-label': props.ariaLabel || t('editor.edit'),
      },
      handleDrop: (_, event) => {
        const files = Array.from(event.dataTransfer?.files ?? [])
        if (!files.length) return false
        event.preventDefault()
        void uploadFiles(files)
        return true
      },
    },
    onSelectionUpdate: ({ editor }) => {
      codeLanguage.value = editor.isActive('codeBlock') ? editor.getAttributes('codeBlock').language ?? '' : null
    },
    onUpdate: ({ editor }) => {
      codeLanguage.value = editor.isActive('codeBlock') ? editor.getAttributes('codeBlock').language ?? '' : null
      if (loadingVisual || tab.value !== 'visual') return
      const markdown = editorMarkdown(editor)
      const next = markdown === canonicalSource ? originalSource : markdown
      lastSource = next
      emit('update:modelValue', next)
    },
  })
  if (!updateVisual(value.value)) {
    visualUnavailable.value = true
    tab.value = lastEditMode.value = 'write'
  }
})

watch(() => props.modelValue, (source) => {
  if (tab.value !== 'visual' || source === lastSource) return
  if (!updateVisual(source ?? '')) {
    visualUnavailable.value = true
    tab.value = lastEditMode.value = 'write'
  }
})

onBeforeUnmount(() => {
  destroyed = true
  visualEditor.value?.destroy()
})
const textarea = ref<HTMLTextAreaElement>()
const fileInput = ref<HTMLInputElement>()

const value = computed(() => props.modelValue ?? '')
const bounded = computed(() => props.fill || Boolean(props.fixedHeight))
const contentStyle = computed(() =>
  props.fill ? undefined : props.fixedHeight ? { height: props.fixedHeight } : { minHeight: props.minHeight },
)

const IMAGE_ACCEPT = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']
const MAX_IMAGE_BYTES = 5 * 1024 * 1024

function commit(next: string, selectStart?: number, selectEnd?: number): void {
  emit('update:modelValue', next)
  if (selectStart === undefined) return
  void nextTick(() => {
    const el = textarea.value
    if (!el) return
    el.focus()
    el.setSelectionRange(selectStart, selectEnd ?? selectStart)
  })
}

function surround(before: string, after = before, fallback = ''): void {
  if (tab.value === 'preview') return
  if (tab.value === 'visual' && visualEditor.value) {
    const editor = visualEditor.value
    const chain = editor.chain().focus()
    if (before === '**') chain.toggleBold().run()
    else if (before === '*') chain.toggleItalic().run()
    else if (before === '`') chain.toggleCode().run()
    else if (before.includes('```')) chain.toggleCodeBlock().run()
    else if (before === '$') {
      const { from, to } = editor.state.selection
      const latex = editor.state.doc.textBetween(from, to) || fallback
      chain.insertContent({ type: 'inlineMath', attrs: { latex } }).run()
    }
    return
  }
  const el = textarea.value
  const text = value.value
  const start = el?.selectionStart ?? text.length
  const end = el?.selectionEnd ?? text.length
  const selected = text.slice(start, end) || fallback
  const next = text.slice(0, start) + before + selected + after + text.slice(end)
  commit(next, start + before.length, start + before.length + selected.length)
}

function prefixLines(prefix: string): void {
  if (tab.value === 'preview') return
  if (tab.value === 'visual' && visualEditor.value) {
    const chain = visualEditor.value.chain().focus()
    if (prefix === '## ') chain.toggleHeading({ level: 2 }).run()
    else if (prefix === '> ') chain.toggleBlockquote().run()
    else if (prefix === '- ') chain.toggleBulletList().run()
    else if (prefix === '1. ') chain.toggleOrderedList().run()
    return
  }
  const el = textarea.value
  const text = value.value
  const start = el?.selectionStart ?? text.length
  const end = el?.selectionEnd ?? text.length
  const lineStart = text.lastIndexOf('\n', start - 1) + 1
  const block = text.slice(lineStart, end)
  const nextBlock = block
    .split('\n')
    .map((line) => `${prefix}${line}`)
    .join('\n')
  const next = text.slice(0, lineStart) + nextBlock + text.slice(end)
  commit(next, lineStart, lineStart + nextBlock.length)
}

function indentParagraph(): void {
  if (tab.value === 'visual' && visualEditor.value) {
    indentTiptapParagraphs(visualEditor.value)
    return
  }
  const el = textarea.value
  if (!el || tab.value !== 'write') return
  const edit = firstLineIndent(el.value, el.selectionStart, el.selectionEnd)
  if (!edit) return
  const direction = el.selectionDirection
  const scrollTop = el.scrollTop
  const next = el.value.slice(0, edit.from) + edit.replacement + el.value.slice(edit.to)
  el.focus({ preventScroll: true })
  el.setSelectionRange(edit.from, edit.to)
  // A native text edit on the textarea keeps Ctrl+Z / Ctrl+Y functional.
  // The existing input listener synchronizes v-model without replacing the field.
  let inputFired = false
  const markInput = () => { inputFired = true }
  el.addEventListener('input', markInput)
  try {
    if (typeof document.execCommand === 'function') {
      document.execCommand('insertText', false, edit.replacement)
    }
  } catch {
    // A browser without the native editing command uses the fallback below.
  } finally {
    el.removeEventListener('input', markInput)
  }
  if (el.value !== next) {
    el.value = next
    emit('update:modelValue', next)
  } else if (!inputFired) {
    emit('update:modelValue', next)
  }
  void nextTick(() => {
    el.setSelectionRange(edit.selectionStart, edit.selectionEnd, direction)
    el.scrollTop = scrollTop
  })
}

function insertImageMarkup(name: string, url: string): void {
  if (destroyed) return
  if (tab.value === 'visual' && visualEditor.value) {
    visualEditor.value.chain().focus().setImage({ src: url, alt: name }).run()
    return
  }
  const el = textarea.value
  const text = value.value
  const start = el?.selectionStart ?? text.length
  const end = el?.selectionEnd ?? text.length
  const alt = (name || 'image').replace(/([\\[\]])/g, '\\$1')
  const markup = '![' + alt + '](' + url + ')'
  commit(text.slice(0, start) + markup + text.slice(end), start + markup.length)
}

async function uploadFiles(files: File[]): Promise<void> {
  const valid = files.filter((file) => IMAGE_ACCEPT.includes(file.type))
  if (!valid.length) {
    message.error(t('common.imageTypeInvalid'))
    return
  }
  const tip = message.loading(t('common.imageUploading'))
  try {
    for (const file of valid) {
      if (file.size > MAX_IMAGE_BYTES) {
        message.error(t('common.imageTooLarge'))
        continue
      }
      try {
        const result = await uploadImage(file)
        insertImageMarkup(file.name, result.url)
      } catch (error) {
        message.error(error instanceof Error ? error.message : t('common.imageUploadFailed'))
      }
    }
  } finally {
    tip.destroy()
  }
}

function pickImage(): void {
  fileInput.value?.click()
}

function onFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  void uploadFiles(files)
}

function onPaste(event: ClipboardEvent): void {
  const files = Array.from(event.clipboardData?.files ?? [])
  if (!files.length) return
  event.preventDefault()
  event.stopPropagation()
  void uploadFiles(files)
}

function withSelectionLink(): void {
  if (tab.value === 'visual' && visualEditor.value) {
    linkUrl.value = visualEditor.value.getAttributes('link').href ?? 'https://'
    linkOpen.value = !linkOpen.value
    return
  }
  surround('[', '](https://)', t('editor.linkText'))
}

function applyLink(): void {
  const editor = visualEditor.value
  const url = linkUrl.value.trim()
  if (!editor || !/^(https?:\/\/[^\s]+|mailto:[^\s]+|\/(?!\/)[^\s]*)$/i.test(url)) return
  const chain = editor.chain().focus()
  if (editor.state.selection.empty && !editor.isActive('link')) {
    chain.insertContent({ type: 'text', text: url, marks: [{ type: 'link', attrs: { href: url } }] }).run()
  } else {
    chain.extendMarkRange('link').setLink({ href: url }).run()
  }
  linkOpen.value = false
}

function updateCodeLanguage(event: Event): void {
  const language = (event.target as HTMLInputElement).value.trim()
  if (!/^[\w#+.-]{0,32}$/.test(language)) return
  visualEditor.value?.chain().focus().updateAttributes('codeBlock', { language: language || null }).run()
}

function insertTable(): void {
  if (tab.value === 'visual') visualEditor.value?.chain().focus().insertTable({ rows: 3, cols: 2, withHeaderRow: true }).run()
  else if (tab.value === 'write') surround('\n', '\n', '| A | B |\n| --- | --- |\n|  |  |')
}
</script>

<template>
  <Card class="overflow-hidden" :class="fill ? 'flex min-h-0 flex-1 flex-col' : fixedHeight ? 'min-w-0' : ''">
    <div class="flex shrink-0 flex-wrap items-center gap-0.5 border-b border-border bg-muted/40 p-1">
      <TooltipHint :text="t('editor.bold')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.bold')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="surround('**', '**', t('editor.bold'))"
        >
          <Bold class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint :text="t('editor.italic')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.italic')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="surround('*', '*', t('editor.italic'))"
        >
          <Italic class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint v-if="!compact" :text="t('editor.heading')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.heading')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="prefixLines('## ')"
        >
          <Heading2 class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint :text="t('editor.firstLineIndent')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.firstLineIndent')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="indentParagraph"
        >
          <ListIndentIncrease class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint :text="t('editor.quote')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.quote')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="prefixLines('> ')"
        >
          <Quote class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint :text="t('editor.unorderedList')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.unorderedList')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="prefixLines('- ')"
        >
          <List class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint :text="t('editor.orderedList')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.orderedList')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="prefixLines('1. ')"
        >
          <ListOrdered class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint :text="t('editor.inlineCode')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.inlineCode')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="surround('`', '`', 'code')"
        >
          <Code class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint v-if="!compact" :text="t('editor.codeBlock')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.codeBlock')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="surround('\n```\n', '\n```\n', 'code')"
        >
          <Code2 class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint :text="t('editor.link')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.link')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="withSelectionLink"
        >
          <LinkIcon class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint :text="t('editor.image')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.image')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="pickImage"
        >
          <ImagePlus class="size-3.5" />
        </Button>
      </TooltipHint>
      <TooltipHint :text="t('editor.formula')">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('editor.formula')"
          :disabled="tab === 'preview'"
          @mousedown.prevent
          @click="surround('$', '$', 'x^2')"
        >
          <Sigma class="size-3.5" />
        </Button>
      </TooltipHint>

      <TooltipHint v-if="!compact" :text="t('editor.table')">
        <Button type="button" variant="ghost" size="icon-xs" :aria-label="t('editor.table')"
          :disabled="tab === 'preview'" @mousedown.prevent @click="insertTable">
          <Table2 class="size-3.5" />
        </Button>
      </TooltipHint>

      <input v-if="tab === 'visual' && codeLanguage !== null" :value="codeLanguage"
        :aria-label="t('editor.codeLanguage')" :placeholder="t('editor.codeLanguage')"
        class="h-7 w-24 rounded border border-border bg-background px-2 text-xs"
        @change="updateCodeLanguage" @keydown.enter.prevent="updateCodeLanguage" />

      <div v-if="linkOpen && tab === 'visual'" class="flex min-w-0 items-center gap-1">
        <input v-model="linkUrl" type="url" :aria-label="t('editor.linkUrl')"
          class="h-7 w-44 rounded border border-border bg-background px-2 text-xs"
          @keydown.enter.prevent="applyLink" @keydown.esc.prevent="linkOpen = false" />
        <Button type="button" size="xs" @click="applyLink">{{ t('editor.link') }}</Button>
      </div>

      <div class="ml-auto flex items-center gap-0.5">
        <TooltipHint :text="tab === 'write' && visualUnavailable ? t('editor.visualUnavailable') : tab === 'write' ? t('editor.visualEdit') : t('editor.sourceEdit')">
          <Button type="button" variant="ghost" size="icon-xs"
            :disabled="tab === 'preview'"
            :aria-label="tab === 'write' ? t('editor.visualEdit') : t('editor.sourceEdit')"
            @click="toggleEditor">
            <Pencil v-if="tab === 'write'" class="size-3.5" />
            <FileCode v-else class="size-3.5" />
          </Button>
        </TooltipHint>
        <TooltipHint :text="tab !== 'preview' ? t('editor.preview') : t('editor.edit')">
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            :aria-label="tab !== 'preview' ? t('editor.preview') : t('editor.edit')"
            @click="togglePreview"
          >
            <Eye v-if="tab !== 'preview'" class="size-3.5" />
            <Pencil v-else class="size-3.5" />
          </Button>
        </TooltipHint>
      </div>
    </div>

    <div v-if="tab === 'visual'" :style="contentStyle"
      class="tiptap-editor-region overflow-auto"
      :class="[bounded ? '[scrollbar-width:none]' : 'resize-y', fill ? 'min-h-0 flex-1' : '']"
      @paste.capture="onPaste">
      <EditorContent v-if="visualEditor" :editor="visualEditor" class="flex min-h-full flex-col" />
    </div>

    <textarea
      v-show="tab === 'write'"
      ref="textarea"
      :value="value"
      :placeholder="placeholder"
      :aria-label="ariaLabel"
      :style="contentStyle"
      class="block w-full border-0 bg-transparent p-3 font-mono text-[13px] leading-6 outline-none placeholder:text-muted-foreground"
      :class="[
        bounded ? 'resize-none overflow-y-auto [scrollbar-width:none]' : 'resize-y',
        fill ? 'min-h-0 flex-1' : '',
      ]"
      @input="emit('update:modelValue', ($event.target as HTMLTextAreaElement).value)"
      @paste="onPaste"
    />
    <div
      v-if="tab === 'preview'"
      :style="contentStyle"
      class="overflow-auto p-4"
      :class="[
        bounded ? '[scrollbar-width:none]' : '',
        fill ? 'min-h-0 flex-1' : '',
      ]"
    >
      <MarkdownView v-if="value" :source="value" :enable-html="enableHtml" />
      <p v-else class="text-sm text-muted-foreground">{{ placeholder || t('editor.empty') }}</p>
    </div>

    <input
      ref="fileInput"
      type="file"
      accept="image/jpeg,image/png,image/webp,image/gif"
      class="hidden"
      @change="onFileChange"
    />
  </Card>
</template>

<style scoped>
.tiptap-editor-region :deep(.tiptap-document) {
  flex: 1;
  min-height: 100px;
  padding: 16px;
  outline: none;
}
.tiptap-editor-region :deep(.tiptap p.is-editor-empty:first-child::before) {
  content: attr(data-placeholder);
  float: left;
  height: 0;
  color: var(--muted-foreground);
  pointer-events: none;
}
.tiptap-editor-region :deep(.tiptap-math) {
  cursor: text;
  border-radius: 2px;
}
.tiptap-editor-region :deep(.tiptap-math-block) {
  margin: 0.85em 0;
}
.tiptap-editor-region :deep(.tiptap-math-input) {
  border: 1px solid var(--border);
  background: var(--background);
  color: var(--foreground);
  padding: 2px 6px;
  font-family: var(--font-mono);
  max-width: 100%;
}
.tiptap-editor-region :deep(.ProseMirror-selectednode) {
  outline: 1px solid var(--ring);
}
.tiptap-editor-region :deep(.selectedCell) {
  background: var(--muted);
}
</style>
