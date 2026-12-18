<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { ref, computed, watch, defineAsyncComponent } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { MessagesSquare, Search } from '@lucide/vue'
import { inbox, type Thread, type Person } from '@/api/inbox'
import { searchUsers } from '@/api/users'
import { useUserStore } from '@/stores/user'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import LineList from '@/components/common/LineList.vue'
import { Input } from '@/components/ui/input'
import { formatDateTime } from '@/utils/format'
import { failure, poll, refreshCounts } from './poll'
import ChatSkeleton from './ChatSkeleton.vue'

const Conversation = defineAsyncComponent({
  loader: () => import('./Conversation.vue'),
  loadingComponent: ChatSkeleton,
  delay: 0,
})
const { t } = useI18n()
const route = useRoute(),
  router = useRouter(),
  store = useUserStore()
const peer = computed(() =>
  typeof route.query.peer === 'string' && /^[a-f0-9-]{36}$/i.test(route.query.peer)
    ? route.query.peer.toLowerCase()
    : '',
)
const threads = ref<Thread[]>([]),
  users = ref<Person[]>([])
const total = ref(0),
  page = ref(1),
  loading = ref(true),
  searching = ref(false)
const keyword = ref('')
const previewPeer = computed(
  () =>
    users.value.find((u) => u.id === peer.value) ??
    threads.value.find((row) => row.peer.id === peer.value)?.peer,
)
let seq = 0
async function load() {
  const id = ++seq
  try {
    const result = await inbox.threads(page.value)
    if (id !== seq) return
    threads.value = result.items
    total.value = result.total
  } catch (e) {
    failure(e)
  } finally {
    if (id === seq) loading.value = false
  }
}
poll(load, 15000)
watch(page, () => void load())
watch(keyword, (term, _, cleanup) => {
  users.value = []
  searching.value = !!term.trim()
  if (!term.trim()) return
  let valid = true
  const timer = setTimeout(async () => {
    try {
      const result = await searchUsers(term.trim())
      if (valid) users.value = result.filter((u) => u.id !== store.user?.id)
    } catch (e) {
      if (valid) failure(e)
    } finally {
      if (valid) searching.value = false
    }
  }, 300)
  cleanup(() => {
    valid = false
    clearTimeout(timer)
  })
})
function choose(id?: string) {
  keyword.value = ''
  void router.push({ path: '/inbox', query: { tab: 'chat', peer: id } })
}
function refresh() {
  void load()
  void refreshCounts()
}
</script>
<template>
  <div class="flex min-h-0 flex-1 overflow-hidden rounded-xl border">
    <aside
      class="w-full min-h-0 flex-col md:flex md:w-80 md:border-r"
      :class="peer ? 'hidden' : 'flex'"
    >
      <div class="relative p-3">
        <Search class="absolute left-6 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          v-model="keyword"
          class="pl-9"
          type="search"
          :placeholder="t('inbox.search')"
          :aria-label="t('inbox.search')"
        />
      </div>
      <LineList v-if="keyword.trim()" :items="users" :loading="searching">
        <template #skeleton><ChatSkeleton list /></template>
        <template #item="{ item: u }">
          <button class="flex w-full items-center gap-3 px-4 py-3 text-sm" @click="choose(u.id)">
            <BaseAvatar :src="u.avatar_url" :name="u.nickname" :size="36" />{{ u.nickname }}
          </button>
        </template>
      </LineList>
      <LineList
        v-else
        v-model:page="page"
        :items="threads"
        :loading="loading"
        :total="total"
        :show-pager="total > 20"
        :show-size-picker="false"
        :empty-text="t('inbox.noChats')"
        :get-key="(row) => row.peer.id"
      >
        <template #skeleton><ChatSkeleton list /></template>
        <template #item="{ item: row }">
          <button
            class="flex w-full items-center gap-3 px-4 py-4 text-left"
            :class="{ 'bg-accent': row.peer.id === peer }"
            @click="choose(row.peer.id)"
          >
            <BaseAvatar :src="row.peer.avatar_url" :name="row.peer.nickname" :size="38" />
            <span class="min-w-0 flex-1">
              <span class="flex items-center justify-between gap-2 text-sm"
                ><strong class="min-w-0"><OverflowText :text="row.peer.nickname || '—'" :focusable="false" /></strong>
                <span
                  v-if="row.unread"
                  class="rounded-full bg-primary px-1.5 text-xs text-primary-foreground"
                  >{{ row.unread }}</span
                >
                <time v-else class="text-[11px] text-muted-foreground">{{
                  formatDateTime(row.latest.created_at)
                }}</time></span
              >
              <OverflowText class="mt-1 block truncate text-xs text-muted-foreground" :text="row.latest.image_count ? t('inbox.imagePreview') : (row.latest.content ?? t('inbox.removed'))" :focusable="false" />
            </span>
          </button>
        </template>
      </LineList>
    </aside>
    <Conversation
      v-if="peer"
      :key="peer"
      :peer="peer"
      :preview="previewPeer"
      @back="choose()"
      @refresh="refresh"
    />
    <div
      v-else
      class="hidden flex-1 flex-col items-center justify-center gap-3 text-sm text-muted-foreground md:flex"
    >
      <MessagesSquare class="size-9" />{{ t('inbox.choose') }}
    </div>
  </div>
</template>
