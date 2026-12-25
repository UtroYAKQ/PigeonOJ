<script setup lang="ts">
import { computed, ref, nextTick, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronLeft, Ellipsis, Reply } from '@lucide/vue'
import {
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuPortal,
  ContextMenuRoot,
  ContextMenuTrigger,
} from 'reka-ui'
import { inbox, type Person, type Letter, type LetterPreview } from '@/api/inbox'
import { followUser, unfollowUser } from '@/api/users'
import { confirmDialog } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import RichComposer from '@/components/community/RichComposer.vue'
import ChatSkeleton from './ChatSkeleton.vue'
import PrivateContent from './PrivateContent.vue'
import LetterQuote from './LetterQuote.vue'
import { letterPreviewText } from './letterPreview'
import UserAvatarNameLinks from '@/components/common/UserAvatarNameLinks.vue'
import { failure, poll } from './poll'
const props = defineProps<{ peer: string; preview?: Person }>()
const emit = defineEmits<{ back: []; refresh: [] }>()
const { t } = useI18n()
const peerUser = ref<Person>(),
  blocked = ref(false),
  following = ref(false),
  followedBy = ref(false),
  waiting = ref(false),
  loading = ref(true),
  more = ref(false),
  followPending = ref(false),
  blockPending = ref(false)
const items = ref<Letter[]>([]),
  history = ref<HTMLElement>(),
  older = ref(false)
const sending = ref(false),
  disconnected = ref(false)
let active = true,
  marked = '',
  pending: Promise<void> | undefined
onUnmounted(() => {
  active = false
})
const composer = ref<InstanceType<typeof RichComposer>>()
const replying = ref<LetterPreview>()
const messageMenu = ref<string>()
const selectedReplyAction = ref<string>()
let quotedFromMenu: string | undefined
function quoteFromMenu(letter: Letter) {
  quotedFromMenu = letter.id
  setReply(letter)
}
function onMenuCloseFocus(event: Event, id: string) {
  if (quotedFromMenu === id) {
    event.preventDefault()
    quotedFromMenu = undefined
  }
}
function updateMessageMenu(id: string, open: boolean) {
  if (open) {
    selectedReplyAction.value = undefined
    messageMenu.value = id
  } else if (messageMenu.value === id) messageMenu.value = undefined
}

function openMessageMenuWithKeyboard(event: KeyboardEvent) {
  if (event.key !== 'ContextMenu' && !(event.shiftKey && event.key === 'F10')) return
  event.preventDefault()
  const trigger = event.currentTarget as HTMLElement
  const rect = trigger.getBoundingClientRect()
  trigger.dispatchEvent(
    new MouseEvent('contextmenu', {
      bubbles: true,
      cancelable: true,
      button: 2,
      clientX: rect.left + rect.width / 2,
      clientY: rect.top + rect.height / 2,
    }),
  )
}

function preserveSelectionMenu(event: MouseEvent) {
  const selection = window.getSelection()
  if (
    selection &&
    !selection.isCollapsed &&
    selection.anchorNode &&
    (event.currentTarget as HTMLElement).contains(selection.anchorNode)
  ) {
    event.stopImmediatePropagation()
  }
}

function suppressBubbleClick(event: MouseEvent, id: string) {
  if (messageMenu.value !== id) return
  event.preventDefault()
  event.stopPropagation()
}
function clearReplyAction() {
  selectedReplyAction.value = undefined
}

function selectReplyAction(event: MouseEvent, letter: Letter) {
  if (window.matchMedia?.('(hover: hover) and (pointer: fine)').matches) return
  const target = event.target
  const bubble = event.currentTarget as HTMLElement
  const selection = window.getSelection()
  if (
    letter.content === null ||
    event.defaultPrevented ||
    (target instanceof Element && target.closest('a, img, button, [role="button"]')) ||
    (selection &&
      !selection.isCollapsed &&
      selection.anchorNode &&
      bubble.contains(selection.anchorNode))
  )
    return
  event.stopPropagation()
  selectedReplyAction.value = selectedReplyAction.value === letter.id ? undefined : letter.id
}

const replyName = computed(() =>
  replying.value?.sender_id === props.peer
    ? (peerUser.value?.nickname ?? '')
    : t('inbox.replySelf'),
)
const replySummary = computed(() =>
  replying.value
    ? letterPreviewText(replying.value, t('inbox.imagePreview'), t('inbox.removed'))
    : '',
)
let replyRevision = 0
interface SendAttempt {
  id: string
  content: string
  images: readonly File[]
  replyToId?: string
  draftRevision: number
  replyRevision: number
}
let attempt: SendAttempt | undefined
let inFlight: SendAttempt | undefined

function newMessageId(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  // randomUUID requires a secure context; use the same CSPRNG for HTTP development.
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6]! & 0x0f) | 0x40
  bytes[8] = (bytes[8]! & 0x3f) | 0x80
  const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('')
  return [
    hex.slice(0, 8),
    hex.slice(8, 12),
    hex.slice(12, 16),
    hex.slice(16, 20),
    hex.slice(20),
  ].join('-')
}

function setReply(letter?: LetterPreview) {
  if (sending.value || (letter && (blocked.value || waiting.value))) return
  clearReplyAction()
  if (replying.value?.id !== letter?.id) {
    replying.value = letter
    replyRevision++
  }
  void nextTick(() => composer.value?.focus())
}

function sameDraft(operation: SendAttempt): boolean {
  return (
    composer.value?.draftRevision() === operation.draftRevision &&
    replyRevision === operation.replyRevision
  )
}

// A lost HTTP response need not mean the send failed. Polling can confirm the
// exact operation too; never clear a different draft or the next conversation.
function finishSending(operation: SendAttempt) {
  if (!active || inFlight !== operation) return
  inFlight = undefined
  sending.value = false
  void nextTick(() => {
    if (active && !sending.value && !blocked.value) composer.value?.focus()
  })
}

function delivered(operation: SendAttempt): boolean {
  if (!active || attempt !== operation) return false
  attempt = undefined
  if (sameDraft(operation)) {
    composer.value?.clear()
    replying.value = undefined
    replyRevision++
  }
  // Either the POST or history can acknowledge the operation. A stuck POST
  // must not keep the editor locked after history confirms delivery.
  finishSending(operation)
  return true
}

const knownLetters = new Set<string>()
function newLetters(letters: Letter[]): Letter[] {
  return letters.filter((letter) => {
    if (knownLetters.has(letter.id)) return false
    knownLetters.add(letter.id)
    return true
  })
}

let atBottom = true
function onScroll() {
  const box = history.value
  if (box) atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 75
}
function onImageLoad() {
  if (atBottom) bottom()
}
function bottom() {
  const box = history.value
  if (box) box.scrollTop = box.scrollHeight
}
async function update() {
  const after = items.value.at(-1)?.id
  const data = await inbox.history(props.peer, after)
  if (!active) return
  disconnected.value = false
  peerUser.value = data.peer
  blocked.value = data.blocked
  if (!followPending.value) {
    following.value = data.is_following
    followedBy.value = data.is_followed_by
  }
  waiting.value = data.waiting_reply
  if (!after) more.value = data.items.length === 50
  const box = history.value
  const follow = !box || box.scrollHeight - box.scrollTop - box.clientHeight < 75 || sending.value
  const incoming = newLetters(data.items)
  items.value.push(...incoming)
  if (
    attempt &&
    data.items.some(
      (letter) => letter.sender_id !== props.peer && letter.client_message_id === attempt?.id,
    )
  )
    delivered(attempt)
  loading.value = false
  await nextTick()
  if (follow && incoming.length) bottom()
  const last = items.value.at(-1)
  if (last && marked !== last.id && !document.hidden && active) {
    await inbox.mark(last.id)
    marked = last.id
    emit('refresh')
  }
}
async function sync() {
  if (pending) return pending
  pending = update()
    .catch((e) => {
      disconnected.value = true
      if (loading.value) failure(e)
    })
    .finally(() => {
      pending = undefined
      loading.value = false
    })
  return pending
}
poll(sync, 4000)
async function previous() {
  const box = history.value
  if (!box || older.value) return
  older.value = true
  try {
    const data = await inbox.history(props.peer, undefined, items.value[0].id)
    if (!active) return
    const height = box.scrollHeight
    items.value.unshift(...newLetters(data.items))
    more.value = data.items.length === 50
    await nextTick()
    box.scrollTop += box.scrollHeight - height
  } catch (e) {
    failure(e)
  } finally {
    older.value = false
  }
}
async function send(content: string, images: File[]) {
  if (!active || sending.value || blocked.value || waiting.value || !composer.value) return
  const replyToId = replying.value?.id
  // A manual retry of the intact failed draft reuses the immutable operation
  // ID. Editing the text, images or quote creates a new logical send.
  if (
    !attempt ||
    !sameDraft(attempt) ||
    attempt.content !== content ||
    attempt.replyToId !== replyToId ||
    attempt.images.length !== images.length ||
    attempt.images.some((file, index) => file !== images[index])
  ) {
    attempt = {
      id: newMessageId(),
      content,
      images: [...images],
      replyToId,
      draftRevision: composer.value.draftRevision(),
      replyRevision,
    }
  }
  const operation = attempt
  inFlight = operation
  sending.value = true
  try {
    await inbox.send(props.peer, operation.content, operation.images, {
      clientMessageId: operation.id,
      replyToId: operation.replyToId,
    })
    if (!delivered(operation)) return
    await pending
    if (active) {
      await sync()
      bottom()
      emit('refresh')
    }
  } catch (e) {
    if (active && attempt === operation) failure(e)
  } finally {
    finishSending(operation)
  }
}
const followLabel = computed(() => {
  if (following.value) return t('social.unfollow')
  return followedBy.value ? t('social.followBack') : t('social.follow')
})
async function toggleFollow() {
  if (followPending.value) return
  followPending.value = true
  try {
    const state = following.value ? await unfollowUser(props.peer) : await followUser(props.peer)
    following.value = state.is_following
    followedBy.value = state.is_followed_by
  } catch (e) {
    failure(e)
  } finally {
    followPending.value = false
  }
}
async function toggle() {
  if (blockPending.value) return
  blockPending.value = true
  try {
    if (
      !blocked.value &&
      !(await confirmDialog({
        title: t('inbox.block'),
        content: t('inbox.confirm'),
        positiveText: t('inbox.block'),
        negativeText: t('action.cancel'),
        danger: true,
      }))
    )
      return
    const value = !blocked.value
    await inbox.block(props.peer, value)
    blocked.value = value
  } catch (e) {
    failure(e)
  } finally {
    blockPending.value = false
  }
}
</script>
<template>
  <section class="flex min-w-0 flex-1 flex-col" @click="clearReplyAction">
    <template v-if="peerUser">
      <header class="flex items-center gap-2 border-b px-3 py-2">
        <Button
          class="md:hidden"
          variant="ghost"
          size="icon"
          :aria-label="t('inbox.chat')"
          @click="emit('back')"
          ><ChevronLeft class="size-4"
        /></Button>
        <UserAvatarNameLinks
          :user-id="peer"
          :nickname="peerUser.nickname"
          :avatar-url="peerUser.avatar_url"
          :avatar-size="32"
          name-class="text-sm font-semibold"
        />
        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <Button
              variant="ghost"
              size="icon-sm"
              class="ml-auto size-7 text-muted-foreground"
              :aria-label="t('action.more')"
            >
              <Ellipsis class="size-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" class="w-40">
            <DropdownMenuItem :disabled="followPending" @select="toggleFollow">
              {{ followLabel }}
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              :variant="blocked ? 'default' : 'destructive'"
              :disabled="blockPending"
              @select="toggle"
            >
              {{ t(blocked ? 'inbox.unblock' : 'inbox.block') }}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </header>
      <p v-if="disconnected" role="status" class="px-4 py-2 text-xs text-muted-foreground">
        {{ t('inbox.retry') }}
      </p>
      <div
        ref="history"
        @scroll="onScroll"
        class="min-h-0 flex-1 space-y-4 overflow-auto bg-muted/20 p-4"
      >
        <Button
          v-if="more"
          variant="ghost"
          size="sm"
          class="mx-auto flex"
          :disabled="older"
          @click="previous"
          >{{ t('inbox.older') }}</Button
        >
        <p v-if="!items.length" class="py-6 text-center text-xs text-muted-foreground">
          {{ t('inbox.start') }}
        </p>
        <div
          v-for="m in items"
          :key="m.id"
          class="flex flex-col gap-1"
          :class="m.sender_id === peer ? 'items-start' : 'items-end'"
        >
          <time class="text-[11px] text-muted-foreground">{{ formatDateTime(m.created_at) }}</time>
          <div
            class="message-action-row flex min-w-0 max-w-[95%] items-center gap-1.5 sm:max-w-[85%] 2xl:max-w-[min(85%,48rem)]"
            :class="{ 'flex-row-reverse': m.sender_id !== peer }"
            :data-reply-selected="selectedReplyAction === m.id ? 'true' : undefined"
          >
            <ContextMenuRoot
              :press-open-delay="500"
              :open="messageMenu === m.id"
              @update:open="updateMessageMenu(m.id, $event)"
            >
              <ContextMenuTrigger
                as="div"
                :disabled="m.content === null"
                :tabindex="m.content === null ? undefined : 0"
                :aria-haspopup="m.content === null ? undefined : 'menu'"
                :aria-keyshortcuts="m.content === null ? undefined : 'Shift+F10 ContextMenu'"
                @keydown.self="openMessageMenuWithKeyboard"
                @contextmenu.capture="preserveSelectionMenu"
                @click.capture="suppressBubbleClick($event, m.id)"
                @click="selectReplyAction($event, m)"
                class="message-row min-w-0 rounded-2xl px-3.5 py-2 text-sm leading-relaxed focus-visible:outline-2 focus-visible:outline-ring [overflow-wrap:anywhere]"
                :class="
                  m.sender_id === peer
                    ? 'rounded-tl-sm border bg-background'
                    : 'rounded-tr-sm bg-primary text-primary-foreground'
                "
              >
                <LetterQuote
                  v-if="m.reply_to && m.content !== null"
                  :letter="m.reply_to"
                  :peer="peerUser"
                  class="mb-2"
                />
                <PrivateContent
                  v-if="m.content"
                  :id="m.id"
                  :content="m.content"
                  :count="m.image_count"
                  @loaded="onImageLoad"
                />
                <span v-else>{{ t('inbox.removed') }}</span>
              </ContextMenuTrigger>
              <ContextMenuPortal>
                <ContextMenuContent
                  :collision-padding="8"
                  class="z-50 min-w-24 rounded-md border border-border/80 bg-popover p-1 text-popover-foreground shadow-md ring-1 ring-border cn-menu-translucent"
                  @close-auto-focus="onMenuCloseFocus($event, m.id)"
                >
                  <ContextMenuItem
                    class="flex min-h-8 cursor-default items-center rounded-sm px-3 py-1.5 text-sm outline-hidden select-none focus:bg-accent focus:text-accent-foreground data-disabled:pointer-events-none data-disabled:opacity-50"
                    :disabled="sending || waiting || blocked || m.content === null"
                    @select="quoteFromMenu(m)"
                  >
                    {{ t('inbox.reply') }}
                  </ContextMenuItem>
                </ContextMenuContent>
              </ContextMenuPortal>
            </ContextMenuRoot>
            <Button
              v-if="m.content !== null"
              type="button"
              variant="ghost"
              size="icon-sm"
              class="reply-action text-muted-foreground"
              :aria-label="t('inbox.reply')"
              :disabled="sending || waiting || blocked"
              @click.stop="setReply(m)"
            >
              <Reply class="size-4" :class="{ '-scale-x-100': m.sender_id !== peer }" />
            </Button>
          </div>
        </div>
      </div>
      <p
        v-if="waiting && !blocked"
        role="status"
        class="border-t px-4 py-2 text-sm text-muted-foreground"
      >
        {{ t('inbox.waiting') }}
      </p>
      <div class="flex flex-col border-t p-3">
        <div
          v-if="replying"
          class="mb-2 flex min-h-5 min-w-0 items-center gap-2 text-[12px] text-muted-foreground"
          data-testid="reply-draft"
        >
          <span class="min-w-0 truncate">
            {{ t('community.comment.replyingTo', { name: replyName }) }}
            <span class="opacity-75"> · {{ replySummary }}</span>
          </span>
          <button
            type="button"
            class="shrink-0 text-brand hover:underline disabled:cursor-not-allowed disabled:opacity-50 disabled:no-underline"
            :aria-label="t('inbox.cancelReply')"
            :disabled="sending"
            @click="setReply()"
          >
            {{ t('action.cancel') }}
          </button>
        </div>
        <RichComposer
          ref="composer"
          private-message
          :busy="sending"
          :disabled="blocked || waiting"
          :placeholder="
            blocked
              ? t('inbox.blocked')
              : replying
                ? t('community.comment.replyPlaceholder', { name: replyName })
                : t('inbox.placeholder')
          "
          :label="t('inbox.send')"
          @send="send"
        />
      </div>
    </template>
    <ChatSkeleton v-else-if="loading" :preview="preview" @back="emit('back')" />
    <div v-else class="list-empty">
      {{ t('common.loadFailed')
      }}<Button variant="ghost" @click="emit('back')">{{ t('inbox.chat') }}</Button>
    </div>
  </section>
</template>

<style scoped>
.reply-action {
  visibility: hidden;
  opacity: 0;
  pointer-events: none;
  flex-shrink: 0;
}
@media not all and (hover: hover) and (pointer: fine) {
  .message-action-row[data-reply-selected='true'] .reply-action {
    visibility: visible;
    opacity: 1;
    pointer-events: auto;
  }
  .message-action-row[data-reply-selected='true'] .reply-action:disabled {
    opacity: 0.5;
    pointer-events: none;
  }
}
@media (hover: hover) and (pointer: fine) {
  .reply-action {
    visibility: visible;
    opacity: 0;
    pointer-events: none;
  }
  .message-action-row:hover .reply-action,
  .message-action-row:has(.message-row:focus-visible) .reply-action,
  .reply-action:focus-visible {
    opacity: 1;
    pointer-events: auto;
  }
  .message-action-row:hover .reply-action:disabled,
  .message-action-row:has(.message-row:focus-visible) .reply-action:disabled {
    opacity: 0.5;
    pointer-events: none;
  }
}
</style>
