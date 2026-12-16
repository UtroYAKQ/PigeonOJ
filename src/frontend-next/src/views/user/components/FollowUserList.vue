<script setup lang="ts">
/**
 * 我的关注 / 我的粉丝列表：分页 + 昵称过滤。
 * 个人中心社交 tab 使用；后端公开列表端点同样可复用。
 */
import { computed, inject, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { UserPlus, UsersRound } from '@lucide/vue'

import { listUserFollowers, listUserFollowing } from '@/api/users'
import EmptyState from '@/components/common/EmptyState.vue'
import LineList from '@/components/common/LineList.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import type { FollowState, UserSocialItem } from '@/types'
import UserSearchDialog from './UserSearchDialog.vue'
import SocialUserRow from './SocialUserRow.vue'

type FollowListMode = 'following' | 'followers'

const props = withDefaults(
  defineProps<{
    userId: string
    mode: FollowListMode
    /** 外部关注动作后自增，触发静默重拉 */
    refreshToken?: number
  }>(),
  { refreshToken: 0 },
)

const { t } = useI18n()
const refreshFollowCounts = inject<(() => Promise<void>) | null>('refreshFollowCounts', null)

const loading = ref(false)
const rows = ref<UserSocialItem[]>([])
const keyword = ref('')
const searchOpen = ref(false)
const { page, pageSize, total, changePage, resetPage, beginLoad, isCurrent } = usePagination()

async function load(silent = false): Promise<void> {
  const seq = beginLoad()
  loading.value = !silent
  try {
    const query = {
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value.trim() || undefined,
    }
    const result =
      props.mode === 'following'
        ? await listUserFollowing(props.userId, query)
        : await listUserFollowers(props.userId, query)
    if (!isCurrent(seq)) return
    rows.value = result.items
    total.value = result.total
  } catch (error) {
    if (!isCurrent(seq)) return
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

function onSearch(): void {
  resetPage()
  void load()
}

function onDialogChanged(): void {
  onSearch()
  void refreshFollowCounts?.()
}

function onPageChange(value: number): void {
  if (value === page.value) return
  changePage(value)
  void load()
}

/** 关注 / 取关只就地更新，不立即重拉列表：
 *  误点取关后该行不会被移除，可直接在同一行再关注回来；翻页 / 刷新 / 切换时才重新同步。 */
function onFollowChange(item: UserSocialItem, state: FollowState): void {
  item.is_following = state.is_following
  item.is_followed_by = state.is_followed_by
  void refreshFollowCounts?.()
}

const emptyText = computed(() => {
  if (keyword.value.trim()) return t('social.noMatch')
  return props.mode === 'following' ? t('social.noFollowing') : t('social.noFollowers')
})

function rowKey(item: UserSocialItem): string {
  return item.id
}

watch(
  () => [props.userId, props.mode, props.refreshToken],
  () => {
    resetPage()
    keyword.value = ''
    void load()
  },
  { immediate: true },
)
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2.5">
    <SearchFilterBar
      :keyword="keyword"
      :placeholder="t('social.filterPlaceholder')"
      @update:keyword="keyword = $event"
      @search="onSearch"
      @reset="onSearch"
    >
      <template #actions>
        <Button variant="outline" size="sm" @click="searchOpen = true">
          <UserPlus class="size-3.5" />
          {{ t('social.addUser') }}
        </Button>
        <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load()" />
      </template>
    </SearchFilterBar>

    <LineList
      :items="rows"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      show-pager
      :get-key="rowKey"
      :empty-text="emptyText"
      @update:page="onPageChange"
    >
      <template #skeleton>
        <div
          v-for="index in 6"
          :key="`social-skeleton-${index}`"
          class="flex items-center gap-3 px-3 py-3"
        >
          <Skeleton class="size-10 shrink-0 rounded-full" />
          <div class="min-w-0 flex-1 space-y-1.5">
            <Skeleton class="h-3.5 w-32" />
            <Skeleton class="h-3 w-1/2" />
          </div>
          <Skeleton class="h-8 w-[70px] rounded-md" />
        </div>
      </template>

      <template #item="{ item }">
        <SocialUserRow :item="item" show-followed-at @change="onFollowChange" />
      </template>

      <template #empty>
        <EmptyState :text="emptyText" :icon="UsersRound" />
      </template>

      <template #pager-left>
        <span class="tabular-nums">{{ t('social.total', { count: total }) }}</span>
      </template>
    </LineList>

    <UserSearchDialog v-model:open="searchOpen" @changed="onDialogChanged" />
  </div>
</template>
