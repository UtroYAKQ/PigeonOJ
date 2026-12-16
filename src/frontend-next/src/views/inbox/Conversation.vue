<script setup lang="ts">
import { computed, ref, nextTick, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronLeft, Ellipsis } from '@lucide/vue'
import { inbox, type Person, type Letter } from '@/api/inbox'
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
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import ReportDialog from '@/components/community/ReportDialog.vue'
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
  disconnected = ref(false),
  reported = ref(''),
  reportOpen = ref(false)
let active = true,
  marked = '',
  pending: Promise<void> | undefined
onUnmounted(() => {
  active = false
})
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
  items.value.push(...data.items)
  loading.value = false
  await nextTick()
  if (follow && data.items.length) bottom()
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
    const height = box.scrollHeight
    items.value.unshift(...data.items)
    more.value = data.items.length === 50
    await nextTick()
    box.scrollTop += box.scrollHeight - height
  } catch (e) {
    failure(e)
  } finally {
    older.value = false
  }
}
const composer = ref<InstanceType<typeof RichComposer>>()
async function send(content: string, images: File[]) {
  if (sending.value || blocked.value || waiting.value) return
  sending.value = true
  try {
    await inbox.send(props.peer, content, images)
    composer.value?.clear()
    await pending
    if (active) {
      await sync()
      bottom()
      emit('refresh')
    }
  } catch (e) {
    failure(e)
  } finally {
    sending.value = false
    await nextTick()
    if (active && !blocked.value) composer.value?.focus()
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
function report(id: string) {
  reported.value = id
  reportOpen.value = true
}
</script>
<template>
  <section class="flex min-w-0 flex-1 flex-col">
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
        <UserProfileLink :user-id="peer" :nickname="peerUser.nickname">
          <BaseAvatar :src="peerUser.avatar_url" :name="peerUser.nickname" :size="32" />
          <strong class="truncate text-sm">{{ peerUser.nickname || '—' }}</strong>
        </UserProfileLink>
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
          <div class="flex items-center gap-3 text-[11px] text-muted-foreground">
            <time>{{ formatDateTime(m.created_at) }}</time>
            <button
              v-if="m.sender_id === peer && m.content"
              class="hover:text-primary"
              @click="report(m.id)"
            >
              {{ t('community.report.short') }}
            </button>
          </div>
          <div
            class="max-w-[85%] rounded-2xl px-3.5 py-2 text-sm leading-relaxed [overflow-wrap:anywhere]"
            :class="
              m.sender_id === peer
                ? 'rounded-tl-sm border bg-background'
                : 'rounded-tr-sm bg-primary text-primary-foreground'
            "
          >
            <PrivateContent
              v-if="m.content"
              :id="m.id"
              :content="m.content"
              :count="m.image_count"
              @loaded="onImageLoad"
            />
            <span v-else>{{ t('inbox.removed') }}</span>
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
      <div class="flex items-end gap-2 border-t p-3">
        <RichComposer
          ref="composer"
          private-message
          :busy="sending"
          :disabled="blocked || waiting"
          :placeholder="t(blocked ? 'inbox.blocked' : 'inbox.placeholder')"
          :label="t('inbox.send')"
          @send="send"
        />
      </div>
      <ReportDialog v-model:open="reportOpen" target-type="message" :target-id="reported" />
    </template>
    <ChatSkeleton v-else-if="loading" :preview="preview" @back="emit('back')" />
    <div v-else class="list-empty">
      {{ t('common.loadFailed')
      }}<Button variant="ghost" @click="emit('back')">{{ t('inbox.chat') }}</Button>
    </div>
  </section>
</template>
