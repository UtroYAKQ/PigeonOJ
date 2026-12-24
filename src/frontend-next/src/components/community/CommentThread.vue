<script setup lang="ts">
import { TooltipHint } from '@/components/ui/tooltip'
import { useRoute } from 'vue-router'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2, MessageSquare, MessageSquarePlus, X } from '@lucide/vue'
import { adminSetCommentStatus, createComment, deleteComment, listComments } from '@/api/community'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import LineList from '@/components/common/LineList.vue'
import CommentThreadSkeleton from '@/components/community/CommentThreadSkeleton.vue'
import ReportDialog from '@/components/community/ReportDialog.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import RichComposer from './RichComposer.vue'
import { useUserStore } from '@/stores/user'
import { confirmDialog, message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import { renderCommentMarkdown } from '@/utils/markdown'
import type { CommentNode, CommentTargetType } from '@/types'

const props = withDefaults(
  defineProps<{
    targetType: CommentTargetType
    targetId: string
    /** 禁止新评论 / 回复（例如内容下架、关闭评论功能）。 */
    disabled?: boolean
    /** 团队等只读上下文：评论可读，所有用户写入操作隐藏。 */
    readonly?: boolean
    adminMode?: boolean
    /** 管理端查看举报时把被举报评论置顶到评论区第一条 */
    pinCommentId?: string
    /** 无卡片外框：嵌入详情页时与页面平铺对齐 */
    flat?: boolean
  }>(),
  { disabled: false, readonly: false, adminMode: false, flat: false },
)

const { t } = useI18n()
const userStore = useUserStore()
const canComment = computed(() =>
  userStore.isLoggedIn && !props.adminMode && !props.disabled && !props.readonly,
)
const canReport = computed(() => userStore.isLoggedIn && !props.adminMode && !props.readonly)
const canDelete = (node: CommentNode) => !node.is_deleted && userStore.isLoggedIn &&
  (!props.readonly || props.adminMode) && (node.author?.id === userStore.user?.id || props.adminMode)

const route = useRoute()
const focusCommentId = computed(() => {
  const id = route?.query?.comment
  return !props.adminMode && typeof id === 'string' &&
    /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(id)
    ? id.toLowerCase()
    : undefined
})
const highlightedCommentId = ref<string>()
const highlightHoldMs = 1600
let highlightTimer: ReturnType<typeof setTimeout> | undefined
let loadSequence = 0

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

const composer = ref<InstanceType<typeof RichComposer>>()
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
const replyTo = ref<{ parentId: string; replyToId?: string; name: string } | null>(null)

const expanded = ref<Record<string, CommentNode[] | undefined>>({})
const replyLoading = ref<Record<string, boolean>>({})

const reportOpen = ref(false)
const reportTargetId = ref('')

async function load(): Promise<void> {
  const sequence = ++loadSequence
  loading.value = true
  try {
    const result = await listComments({
      target_type: props.targetType,
      target_id: props.targetId,
      page: page.value,
      page_size: pageSize,
      include_deleted: props.adminMode || undefined,
      ...(focusCommentId.value ? { focus_comment_id: focusCommentId.value } : {}),
    })
    if (sequence !== loadSequence) return
    comments.value = result.items
    total.value = result.total
    expanded.value = {}
    replyLoading.value = {}
  } catch (error) {
    if (sequence === loadSequence) {
      message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    }
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

function changePage(value: number): void {
  page.value = value
  void load()
}

function authorName(node: CommentNode): string {
  return node.author?.nickname ?? t('community.comment.deletedAuthor')
}

function openComposer(): void {
  if (!canComment.value) return
  syncComposerPosition()
  composerOpen.value = true
  void nextTick(() => composer.value?.focus())
}

function toggleComposer(): void {
  if (composerOpen.value) closeComposer()
  else openComposer()
}

function closeComposer(): void {
  composerOpen.value = false
  replyTo.value = null
}

function beginReply(node: CommentNode): void {
  if (!canComment.value) return
  replyTo.value = {
    parentId: node.parent_id ?? node.id,
    replyToId: node.parent_id ? node.id : undefined,
    name: authorName(node),
  }
  openComposer()
}

function cancelReply(): void {
  replyTo.value = null
}

async function submit(payload: string): Promise<void> {
  if (!canComment.value) return
  submitting.value = true
  try {
    await createComment({
      target_type: props.targetType,
      target_id: props.targetId,
      parent_id: replyTo.value?.parentId,
      ...(replyTo.value?.replyToId ? { reply_to_id: replyTo.value.replyToId } : {}),
      content: payload,
    })
    message.success(t('community.comment.sent'))
    composer.value?.clear()
    replyTo.value = null
    composerOpen.value = false
    await load()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    submitting.value = false
  }
}

async function toggleReplies(node: CommentNode): Promise<void> {
  if (expanded.value[node.id]) {
    delete expanded.value[node.id]
    expanded.value = { ...expanded.value }
    return
  }
  const sequence = loadSequence
  replyLoading.value[node.id] = true
  try {
    const result = await listComments({
      target_type: props.targetType,
      target_id: props.targetId,
      parent_id: node.id,
      page: 1,
      page_size: 100,
      include_deleted: props.adminMode || undefined,
    })
    if (sequence !== loadSequence) return
    const focusedReply = node.replies.find((reply) => reply.id === focusCommentId.value)
    expanded.value[node.id] = focusedReply
      ? [focusedReply, ...result.items.filter((reply) => reply.id !== focusedReply.id)]
      : result.items
  } catch (error) {
    if (sequence === loadSequence) {
      message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    }
  } finally {
    if (sequence === loadSequence) replyLoading.value[node.id] = false
  }
}

async function removeComment(node: CommentNode): Promise<void> {
  if (!canDelete(node)) return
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
  if (!canReport.value) return
  reportTargetId.value = node.id
  reportOpen.value = true
}

function clearCommentHighlight(): void {
  clearTimeout(highlightTimer)
  highlightTimer = undefined
  highlightedCommentId.value = undefined
}

async function initialLoad() {
  page.value = 1
  clearCommentHighlight()
  const id = focusCommentId.value
  const loadingPage = load()
  const sequence = loadSequence
  await loadingPage
  if (!id || sequence !== loadSequence) return
  await nextTick()
  if (sequence !== loadSequence) return
  const target = bodyHost.value?.querySelector<HTMLElement>('#comment-' + id)
  if (!target) return
  highlightedCommentId.value = id
  highlightTimer = setTimeout(clearCommentHighlight, highlightHoldMs)
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  target.scrollIntoView({ block: 'center', behavior: reducedMotion ? 'instant' : 'smooth' })
}

watch([() => props.targetType, () => props.targetId, focusCommentId], initialLoad)
watch(canComment, (allowed) => {
  if (!allowed) closeComposer()
})
watch(canReport, (allowed) => {
  if (!allowed) reportOpen.value = false
})

onMounted(() => {
  window.addEventListener('resize', syncComposerPosition)
  if (bodyHost.value) {
    bodyObserver = new ResizeObserver(syncComposerPosition)
    bodyObserver.observe(bodyHost.value)
  }
  void initialLoad()
})

onUnmounted(() => {
  loadSequence++
  clearCommentHighlight()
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
        v-if="canComment"
        variant="ghost"
        size="xs"
        class="ml-auto text-[12px]"
        @click="toggleComposer"
      >
        <MessageSquarePlus class="size-3.5" />
        {{ t('community.comment.write') }}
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
          <CommentThreadSkeleton :header="false" />
        </template>
        <template #item="{ item: node }">
          <div :id="'comment-' + node.id" class="comment-item comment-focus-target py-3.5" :class="{ 'comment-focused': highlightedCommentId === node.id }">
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
                    v-if="canComment && !node.is_deleted && !node.parent_id"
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
                    v-if="!node.is_deleted && canReport"
                    type="button"
                    class="transition-colors hover:text-foreground"
                    @click="openReport(node)"
                  >
                    {{ t('community.report.short') }}
                  </button>
                  <button
                    v-if="canDelete(node)"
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
                    class="comment-focus-target text-[12.5px]"
                    :class="{ 'comment-focused': highlightedCommentId === reply.id }"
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
                          <span v-if="reply.reply_to" class="text-muted-foreground">
                            {{
                              t('community.comment.replyingTo', {
                                name:
                                  reply.reply_to.author?.nickname ??
                                  t('community.comment.deletedReplyTarget'),
                              })
                            }}
                          </span>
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
                        <div class="mt-1 flex flex-wrap items-center gap-3 text-[11.5px] text-muted-foreground">
                          <button
                            v-if="!reply.is_deleted && canComment"
                            type="button"
                            class="hover:text-foreground"
                            @click="beginReply(reply)"
                          >
                            {{ t('community.comment.reply') }}
                          </button>
                          <button
                            v-if="!reply.is_deleted && canReport"
                            type="button"
                            class="hover:text-foreground"
                            @click="openReport(reply)"
                          >
                            {{ t('community.report.short') }}
                          </button>
                          <button
                            v-if="canDelete(reply)"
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
    <div v-if="composerOpen && canComment" class="h-36" aria-hidden="true" />

    <div
      v-if="canComment"
      v-show="composerOpen"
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
        <TooltipHint :text="t('community.comment.collapse')">
          <button
            type="button"
            class="ml-auto text-muted-foreground transition-colors hover:text-foreground"
            :aria-label="t('community.comment.collapse')"
            @click="closeComposer"
          >
            <X class="size-3.5" />
          </button>
        </TooltipHint>
      </div>
      <RichComposer
        ref="composer"
        :busy="submitting"
        :disabled="disabled || !composerOpen"
        :placeholder="
          replyTo
            ? t('community.comment.replyPlaceholder', { name: replyTo.name })
            : t('community.comment.placeholder')
        "
        :label="t('community.comment.submit')"
        @send="submit"
      />
    </div>


    <ReportDialog v-if="canReport" v-model:open="reportOpen" target-type="comment" :target-id="reportTargetId" />
  </component>
</template>
<style scoped>
.comment-item {
  animation: comment-in 180ms ease-out both;
}

@keyframes comment-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

.comment-focus-target {
  transition: background-color 600ms ease-out;
}

.comment-focused {
  background-color: var(--accent);
  transition: none;
}

@media (prefers-reduced-motion: reduce) {
  .comment-item {
    animation: none;
  }

  .comment-focus-target {
    transition: none;
  }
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
