<script setup lang="ts">
/** 查找用户弹窗：按昵称搜索并直接关注 / 回关。 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2, Search, UsersRound } from '@lucide/vue'

import { searchUsers } from '@/api/users'
import EmptyState from '@/components/common/EmptyState.vue'
import LineList from '@/components/common/LineList.vue'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { message } from '@/utils/feedback'
import type { FollowState, UserSocialItem } from '@/types'
import SocialUserRow from './SocialUserRow.vue'

const props = defineProps<{
  open: boolean
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  changed: []
}>()

const { t } = useI18n()

const keyword = ref('')
const results = ref<UserSocialItem[]>([])
const loading = ref(false)
const searched = ref(false)
/** 仅首次搜索（无既有结果）展示骨架；输入过程中的后台请求保留当前结果，避免闪烁 */
const showSkeleton = computed(() => loading.value && results.value.length === 0)
let timer: number | null = null
let requestSeq = 0

function clearTimer(): void {
  if (timer !== null) {
    window.clearTimeout(timer)
    timer = null
  }
}

function resetSearch(): void {
  clearTimer()
  requestSeq += 1
  keyword.value = ''
  results.value = []
  loading.value = false
  searched.value = false
}

function scheduleSearch(): void {
  clearTimer()
  if (!keyword.value.trim()) {
    requestSeq += 1
    results.value = []
    loading.value = false
    searched.value = false
    return
  }
  timer = window.setTimeout(() => void runSearch(), 300)
}

async function runSearch(): Promise<void> {
  const needle = keyword.value.trim()
  if (!needle) return
  clearTimer()
  const seq = ++requestSeq
  loading.value = true
  try {
    const data = await searchUsers(needle)
    if (seq !== requestSeq) return
    results.value = data
    searched.value = true
  } catch (error) {
    if (seq !== requestSeq) return
    message.error(error instanceof Error ? error.message : t('social.searchEmpty'))
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function onItemChange(item: UserSocialItem, state: FollowState): void {
  item.is_following = state.is_following
  item.is_followed_by = state.is_followed_by
  emit('changed')
}

function rowKey(item: UserSocialItem): string {
  return item.id
}

watch(
  () => props.open,
  (open) => {
    if (open) resetSearch()
  },
)
</script>

<template>
  <Dialog :open="open" @update:open="emit('update:open', $event)">
    <DialogContent class="sm:max-w-[480px]">
      <DialogHeader>
        <DialogTitle class="text-[15px] font-semibold">
          {{ t('social.searchTitle') }}
        </DialogTitle>
        <DialogDescription class="text-[12.5px]">
          {{ t('social.searchDescription') }}
        </DialogDescription>
      </DialogHeader>

      <div class="relative">
        <Search
          class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
        />
        <Input
          v-model="keyword"
          type="search"
          autocomplete="off"
          maxlength="64"
          class="h-9 pl-8 pr-9 text-[13px]"
          :placeholder="t('social.searchPlaceholder')"
          @input="scheduleSearch"
          @keyup.enter="runSearch"
        />
        <Loader2
          v-if="loading"
          class="absolute right-3 top-1/2 size-3.5 -translate-y-1/2 animate-spin text-muted-foreground"
        />
      </div>

      <div
        v-if="!searched && !loading && !results.length"
        class="grid min-h-[240px] place-items-center py-10 text-sm text-muted-foreground"
      >
        {{ t('social.searchHint') }}
      </div>
      <div
        v-else
        class="min-h-[240px] max-h-[min(50vh,360px)] overflow-hidden transition-opacity"
        :class="{ 'opacity-70': loading && results.length > 0 }"
        :aria-busy="loading"
      >
        <LineList
          :items="results"
          :loading="showSkeleton"
          :skeleton-count="3"
          :get-key="rowKey"
          :empty-text="t('social.searchEmpty')"
        >
          <template #item="{ item }">
            <SocialUserRow :item="item" @change="onItemChange" />
          </template>
          <template #empty>
            <EmptyState :text="t('social.searchEmpty')" :icon="UsersRound" />
          </template>
        </LineList>
      </div>
    </DialogContent>
  </Dialog>
</template>
