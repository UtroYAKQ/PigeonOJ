<script setup lang="ts">
import { useRoute } from 'vue-router'
import { inbox } from '@/api/inbox'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ImagePlus, Loader2, MessageSquare, MessageSquarePlus, Send, Smile, X } from '@lucide/vue'
import { EditorContent, useEditor } from '@tiptap/vue-3'
import StarterKit from '@tiptap/starter-kit'
import Image from '@tiptap/extension-image'
import Placeholder from '@tiptap/extension-placeholder'
import { Markdown } from 'tiptap-markdown'


import { uploadImage } from '@/api/files'
import { adminSetCommentStatus, createComment, deleteComment, listComments } from '@/api/community'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import LineList from '@/components/common/LineList.vue'
import ReportDialog from '@/components/community/ReportDialog.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { InputGroup } from '@/components/ui/input-group'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useUserStore } from '@/stores/user'
import { confirmDialog, message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import { renderCommentMarkdown } from '@/utils/markdown'
import type { CommentNode, CommentTargetType } from '@/types'

const props = withDefaults(
  defineProps<{
    targetType: CommentTargetType
    targetId: string
    disabled?: boolean
    adminMode?: boolean
    /** 管理端查看举报时把被举报评论置顶到评论区第一条 */
    pinCommentId?: string
    /** 无卡片外框：嵌入详情页时与页面平铺对齐 */
    flat?: boolean
  }>(),
  { disabled: false, adminMode: false, flat: false },
)

const { t } = useI18n()
const userStore = useUserStore()

const comments = ref<CommentNode[]>([])
/** 举报详情：把被举报的一级评论移到列表第一条，不额外做独立区域 */
const orderedComments = computed(() => {
  const pinId = props.pinCommentId
  if (!pinId) return comments.value
  const index = comments.value.findIndex((node) => node.id === pinId)
  if (index <= 0) return comments.value
  const ordered = [...comments.value]
  const [pinned] = ordered.splice(index, 1)
  return [pinned, ...ordered]
})
const loading = ref(false)
const page = ref(1)
const pageSize = 10
const total = ref(0)

const content = ref('')
const composerOpen = ref(false)
/** 固定底栏与评论内容同宽：按评论主体实测位置定位，不改原输入条样式 */
const bodyHost = ref<HTMLElement>()
const composerStyle = ref<{ left: string; width: string }>()
let bodyObserver: ResizeObserver | undefined

function syncComposerPosition(): void {
  const rect = bodyHost.value?.getBoundingClientRect()
  if (rect) composerStyle.value = { left: `${rect.left}px`, width: `${rect.width}px` }
}


const submitting = ref(false)
const replyTo = ref<{ id: string; name: string } | null>(null)

const expanded = ref<Record<string, CommentNode[] | undefined>>({})
const replyLoading = ref<Record<string, boolean>>({})

const reportOpen = ref(false)
const reportTargetId = ref('')

/** 输入框增强：表情 / 图片（图片入库为 Markdown 语法，渲染走本站文件白名单） */
/** 基础常用表情，避免引入整套表情数据集 */
const BASIC_EMOJIS = [
  '😀', '😄', '😁', '😆', '😅', '😂', '🤣', '😊',
  '😇', '🙂', '😉', '😍', '🥰', '😘', '😋', '😜',
  '🤪', '😝', '🤗', '🤔', '🤨', '😐', '😶', '🙄',
  '😏', '😥', '😮', '😯', '😴', '😌', '🥳', '😎',
  '🤓', '🧐', '👍', '👎', '👏', '🙏', '💪', '🤝',
  '👋', '❤️', '🔥', '🎉', '✅', '❌', '⭐', '💯',
]
const IMAGE_ACCEPT = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']
const MAX_IMAGE_BYTES = 5 * 1024 * 1024
const editorHost = ref<HTMLElement>()
const fileInput = ref<HTMLInputElement>()
const emojiOpen = ref(false)
const uploading = ref(false)

/** 评论编辑器：所见即所得，图片直接内联在文字流中 */
const editor = useEditor({
  content: '',
  extensions: [
    StarterKit.configure({ heading: false, horizontalRule: false, gapcursor: false }),
    Image.configure({ inline: true, allowBase64: false }),
    Placeholder.configure({ placeholder: () => t('community.comment.placeholder') }),
    Markdown.configure({
      html: false,
      breaks: true,
      transformPastedText: false,
      transformCopiedText: false,
    }),
  ],
  editorProps: {
    attributes: { class: 'comment-prose' },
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
  if (!files.length) return
  event.preventDefault()
  event.stopPropagation()
  void uploadFiles(files)
}

function onEmojiSelect(emoji: string): void {
  editor.value?.chain().focus().insertContent(emoji).run()
  emojiOpen.value = false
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
  const valid = files.filter((file) => IMAGE_ACCEPT.includes(file.type))
  if (!valid.length) {
    message.error(t('common.imageTypeInvalid'))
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

async function load(): Promise<void> {
  loading.value = true
  try {
    const result = await listComments({
      target_type: props.targetType,
      target_id: props.targetId,
      page: page.value,
      page_size: pageSize,
      include_deleted: props.adminMode || undefined,
    })
    comments.value = result.items
    total.value = result.total
    expanded.value = {}
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    loading.value = false
  }
}

function changePage(value: number): void {
  page.value = value
  void load()
}

function authorName(node: CommentNode): string {
  return node.author?.nickname ?? t('community.comment.deletedAuthor')
}

function focusComposer(): void {
  const current = editor.value
  if (!current) return
  // Tiptap 的 focus 命令会调用 view.focus()，浏览器会把页面滚到底部编辑器，
  // 导致上方评论列表滚出视口；这里用 preventScroll 只聚焦不滚动。
  const dom = current.view.dom as HTMLElement
  dom.focus({ preventScroll: true })
  current.commands.setTextSelection(current.state.doc.content.size)
}

function openComposer(): void {
  syncComposerPosition()
  composerOpen.value = true
  void nextTick(focusComposer)
}

function toggleComposer(): void {
  if (composerOpen.value) closeComposer()
  else openComposer()
}

function closeComposer(): void {
  composerOpen.value = false
  replyTo.value = null
  emojiOpen.value = false
}

function beginReply(node: CommentNode): void {
  replyTo.value = { id: node.parent_id ?? node.id, name: authorName(node) }
  openComposer()
}

function cancelReply(): void {
  replyTo.value = null
}

async function submit(): Promise<void> {
  const payload = content.value.trim()
  if (!payload) {
    message.warning(t('community.comment.empty'))
    return
  }
  if (payload.length > 2000) {
    message.warning(t('community.comment.tooLong'))
    return
  }
  submitting.value = true
  try {
    await createComment({
      target_type: props.targetType,
      target_id: props.targetId,
      parent_id: replyTo.value?.id,
      content: payload,
    })
    message.success(t('community.comment.sent'))
    content.value = ''
    editor.value?.commands.clearContent(true)
    replyTo.value = null
    composerOpen.value = false
    await load()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    submitting.value = false
  }
}

async function toggleReplies(node: CommentNode, replyPage = 1): Promise<void> {
  if (expanded.value[node.id]) {
    delete expanded.value[node.id]
    expanded.value = { ...expanded.value }
    return
  }
  replyLoading.value[node.id] = true
  try {
    const result = await listComments({
      target_type: props.targetType,
      target_id: props.targetId,
      parent_id: node.id,
      page: replyPage,
      page_size: 100,
      include_deleted: props.adminMode || undefined,
    })
    expanded.value[node.id] = result.items
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    replyLoading.value[node.id] = false
  }
}

async function removeComment(node: CommentNode): Promise<void> {
  const ok = await confirmDialog({
    title: t('community.comment.deleteTitle'),
    content: t('community.comment.deleteConfirm'),
    positiveText: t('action.delete'),
    negativeText: t('action.cancel'),
    danger: true,
  })
  if (!ok) return
  try {
    await deleteComment(node.id)
    message.success(t('common.success'))
    await load()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  }
}

async function restoreComment(node: CommentNode): Promise<void> {
  try {
    await adminSetCommentStatus(node.id, false)
    message.success(t('community.comment.restore'))
    await load()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  }
}

function openReport(node: CommentNode): void {
  reportTargetId.value = node.id
  reportOpen.value = true
}

const route = useRoute()
async function initialLoad() {
  const id = route?.query?.comment
  if (props.adminMode || typeof id !== 'string' || !/^[a-f0-9-]{36}$/i.test(id)) return load()
  try {
    const location = await inbox.locate(id)
    page.value = location.page
    await load()
    const parent = comments.value.find((node) => node.id === location.parent_id)
    if (parent) await toggleReplies(parent, location.reply_page)
    await nextTick()
    const target = document.getElementById('comment-' + id)
    target?.scrollIntoView({ block: 'center' })
    target?.animate?.([{ backgroundColor: 'var(--accent)' }, { backgroundColor: 'transparent' }], 2500)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    await load()
  }
}

onMounted(() => {
  window.addEventListener('resize', syncComposerPosition)
  if (bodyHost.value) {
    bodyObserver = new ResizeObserver(syncComposerPosition)
    bodyObserver.observe(bodyHost.value)
  }
  void initialLoad()
})

onUnmounted(() => {
  window.removeEventListener('resize', syncComposerPosition)
  bodyObserver?.disconnect()
})
</script>

<template>
  <component :is="flat ? 'div' : Card">
    <header
      class="flex items-center gap-2 border-b border-border py-3"
      :class="{ 'px-4': !flat }"
    >
      <MessageSquare class="size-4 text-muted-foreground" />
      <h2 class="text-[13.5px] font-semibold">{{ t('community.comment.title') }}</h2>
      <span class="text-[12px] tabular-nums text-muted-foreground">{{ total }}</span>
      <Button
        v-if="userStore.isLoggedIn && !adminMode"
        variant="ghost"
        size="xs"
        class="ml-auto text-[12px]"
        @click="toggleComposer"
      >
        <MessageSquarePlus class="size-3.5" />
        {{ composerOpen ? t('community.comment.collapse') : t('community.comment.write') }}
      </Button>
    </header>

    <div ref="bodyHost" class="space-y-3 py-3" :class="{ 'px-4': !flat }">

      <LineList
        :items="orderedComments"
        :loading="loading && !comments.length"
        :empty-text="t('community.comment.emptyText')"
        :get-key="(node: CommentNode) => node.id"
        :show-pager="total > pageSize"
        :total="total"
        :page="page"
        :page-size="pageSize"
        @update:page="changePage"
      >
        <template #skeleton>
          <div class="grid h-24 place-items-center">
            <Loader2 class="size-6 animate-spin text-muted-foreground" />
          </div>
        </template>
        <template #item="{ item: node }">
          <div :id="'comment-' + node.id" class="py-3.5">
            <div class="flex items-start gap-2.5">
              <UserProfileLink :user-id="node.is_deleted ? null : node.author?.id" :nickname="authorName(node)" class="shrink-0">
                <BaseAvatar :src="node.author?.avatar_url" :name="authorName(node)" :size="28" />
              </UserProfileLink>
              <div class="min-w-0 flex-1">
                <div class="flex flex-wrap items-center gap-2">
                  <UserProfileLink
                    :user-id="node.is_deleted ? null : node.author?.id"
                    :nickname="authorName(node)"
                    class="text-[12.5px] font-medium"
                  />
                  <span class="text-[11.5px] tabular-nums text-muted-foreground">
                    {{ formatDateTime(node.created_at) }}
                  </span>
                  <span
                    v-if="node.is_deleted"
                    class="rounded border border-border bg-muted px-1.5 text-[10px] text-muted-foreground"
                  >
                    {{ t('community.comment.deletedTag') }}
                  </span>
                </div>
                <div
                  v-if="node.content != null"
                  class="comment-body mt-1 break-words text-[13px] leading-6"
                  v-html="renderCommentMarkdown(node.content)"
                />
                <p v-else class="mt-1 text-[13px] italic text-muted-foreground">
                  {{ t('community.comment.deletedContent') }}
                </p>

                <div
                  class="mt-1.5 flex flex-wrap items-center gap-3 text-[12px] text-muted-foreground"
                >
                  <button
                    v-if="userStore.isLoggedIn && !adminMode && !node.is_deleted && !node.parent_id"
                    type="button"
                    class="transition-colors hover:text-foreground"
                    @click="beginReply(node)"
                  >
                    {{ t('community.comment.reply') }}
                  </button>
                  <button
                    v-if="node.is_deleted && adminMode"
                    type="button"
                    class="transition-colors hover:text-foreground"
                    @click="restoreComment(node)"
                  >
                    {{ t('community.comment.restore') }}
                  </button>
                  <button
                    v-if="!node.is_deleted && userStore.isLoggedIn && !adminMode"
                    type="button"
                    class="transition-colors hover:text-foreground"
                    @click="openReport(node)"
                  >
                    {{ t('community.report.short') }}
                  </button>
                  <button
                    v-if="
                      !node.is_deleted &&
                      userStore.isLoggedIn &&
                      (node.author?.id === userStore.user?.id || adminMode)
                    "
                    type="button"
                    class="transition-colors hover:text-destructive"
                    @click="removeComment(node)"
                  >
                    {{ t('action.delete') }}
                  </button>
                  <button
                    v-if="node.reply_count > 0"
                    type="button"
                    class="transition-colors hover:text-foreground"
                    @click="toggleReplies(node)"
                  >
                    {{ t('community.comment.viewAllReplies', { count: node.reply_count }) }}
                  </button>
                </div>

                <ul
                  v-if="node.replies.length || expanded[node.id]"
                  class="mt-2.5 space-y-2.5 border-l-2 border-border pl-3"
                >
                  <li
                    v-for="reply in expanded[node.id] ?? node.replies"
                    :key="reply.id"
                    :id="'comment-' + reply.id"
                    class="text-[12.5px]"
                  >
                    <div class="flex items-start gap-2">
                      <UserProfileLink :user-id="reply.is_deleted ? null : reply.author?.id" :nickname="authorName(reply)" class="shrink-0">
                        <BaseAvatar
                          :src="reply.author?.avatar_url"
                          :name="authorName(reply)"
                          :size="20"
                          class="mt-0.5 shrink-0"
                        />
                      </UserProfileLink>
                      <div class="min-w-0 flex-1">
                        <div class="flex flex-wrap items-center gap-2">
                          <UserProfileLink
                            :user-id="reply.is_deleted ? null : reply.author?.id"
                            :nickname="authorName(reply)"
                            class="font-medium"
                          />
                          <span class="tabular-nums text-muted-foreground">
                            {{ formatDateTime(reply.created_at) }}
                          </span>
                        </div>
                        <div
                          v-if="reply.content != null"
                          class="comment-body mt-0.5 break-words leading-5"
                          v-html="renderCommentMarkdown(reply.content)"
                        />
                        <p v-else class="mt-0.5 italic text-muted-foreground">
                          {{ t('community.comment.deletedContent') }}
                        </p>
                        <div class="mt-1 flex items-center gap-3 text-[11.5px] text-muted-foreground">
                          <button
                            v-if="!reply.is_deleted && userStore.isLoggedIn && !adminMode"
                            type="button"
                            class="hover:text-foreground"
                            @click="openReport(reply)"
                          >
                            {{ t('community.report.short') }}
                          </button>
                          <button
                            v-if="
                              !reply.is_deleted &&
                              userStore.isLoggedIn &&
                              (reply.author?.id === userStore.user?.id || adminMode)
                            "
                            type="button"
                            class="hover:text-destructive"
                            @click="removeComment(reply)"
                          >
                            {{ t('action.delete') }}
                          </button>
                        </div>
                      </div>
                    </div>
                  </li>
                </ul>
                <div
                  v-if="replyLoading[node.id]"
                  class="mt-2 flex items-center gap-1.5 text-[12px] text-muted-foreground"
                >
                  <Loader2 class="size-3.5 animate-spin" />
                  {{ t('common.loading') }}
                </div>
              </div>
            </div>
          </div>
        </template>
      </LineList>
    </div>

    <!-- 固定浮层：无论评论滚到哪里，输入框都贴在当前视口底部 -->
    <div v-if="composerOpen && !adminMode" class="h-36" aria-hidden="true" />

    <div
      v-if="composerOpen && userStore.isLoggedIn && !adminMode"
      class="fixed bottom-0 z-10 border-t border-border bg-background/95 py-3 backdrop-blur"
      :style="composerStyle"
      :class="{ 'px-4': !flat }"
    >
      <div class="mb-2 flex min-h-5 items-center gap-2 text-[12px] text-muted-foreground">
        <template v-if="replyTo">
          {{ t('community.comment.replyingTo', { name: replyTo.name }) }}
          <button type="button" class="text-brand hover:underline" @click="cancelReply">
            {{ t('action.cancel') }}
          </button>
        </template>
        <button
          type="button"
          class="ml-auto text-muted-foreground transition-colors hover:text-foreground"
          :aria-label="t('community.comment.collapse')"
          :title="t('community.comment.collapse')"
          @click="closeComposer"
        >
          <X class="size-3.5" />
        </button>
      </div>
      <InputGroup class="min-w-0 flex-1 flex-col items-stretch">
          <div ref="editorHost" class="comment-editor" @paste.capture="onPaste">
            <EditorContent v-if="editor" :editor="editor" />
          </div>
          <div class="flex items-center justify-between gap-2 border-t border-border/60 px-2 py-1">
            <div class="flex items-center gap-0.5">
              <Popover v-model:open="emojiOpen">
                <PopoverTrigger as-child>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    class="size-7"
                    :title="t('community.comment.emoji')"
                  >
                    <Smile class="size-4" />
                  </Button>
                </PopoverTrigger>
                <PopoverContent
                  side="top"
                  align="start"
                  class="w-auto border-0 bg-transparent p-0 shadow-none ring-0"
                >
                  <div class="grid w-[272px] grid-cols-8 gap-0.5 border border-border bg-background p-2">
                    <button
                      v-for="emoji in BASIC_EMOJIS"
                      :key="emoji"
                      type="button"
                      class="flex size-8 items-center justify-center text-[20px] leading-none hover:bg-muted"
                      @click="onEmojiSelect(emoji)"
                    >
                      {{ emoji }}
                    </button>
                  </div>
                </PopoverContent>
              </Popover>
              <input
                ref="fileInput"
                type="file"
                class="hidden"
                :accept="IMAGE_ACCEPT.join(',')"
                @change="onFileChange"
              />
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                class="size-7"
                :title="t('community.comment.image')"
                :disabled="uploading"
                @click="pickImage"
              >
                <Loader2 v-if="uploading" class="size-4 animate-spin" />
                <ImagePlus v-else class="size-4" />
              </Button>
            </div>
            <Button size="sm" class="h-7 px-3" :disabled="submitting || disabled" @click="submit">
              <Loader2 v-if="submitting" class="size-3.5 animate-spin" />
              <Send v-else class="size-3.5" />
              {{ t('community.comment.submit') }}
            </Button>
          </div>
        </InputGroup>
    </div>


    <ReportDialog v-model:open="reportOpen" target-type="comment" :target-id="reportTargetId" />
  </component>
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

.comment-body :deep(p) {
  margin: 0;
}

.comment-body :deep(p + p) {
  margin-top: 4px;
}

.comment-body :deep(.comment-image) {
  max-width: 100%;
  max-height: 240px;
  margin: 4px 0;
  border: 1px solid var(--border);
  border-radius: 4px;
  object-fit: contain;
}

.comment-body :deep(a) {
  text-decoration: underline;
  text-underline-offset: 2px;
}

.comment-body :deep(ul),
.comment-body :deep(ol) {
  margin: 4px 0;
  padding-left: 1.25rem;
}

.comment-body :deep(ul) {
  list-style: disc;
}

.comment-body :deep(ol) {
  list-style: decimal;
}

.comment-body :deep(blockquote) {
  margin: 4px 0;
  border-left: 2px solid var(--border);
  padding-left: 8px;
  color: var(--muted-foreground);
}

.comment-body :deep(pre) {
  margin: 4px 0;
  overflow-x: auto;
  border-radius: 4px;
  background: var(--muted);
  padding: 8px;
  font-size: 12px;
}

.comment-body :deep(code) {
  border-radius: 3px;
  background: var(--muted);
  padding: 0 2px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
</style>
