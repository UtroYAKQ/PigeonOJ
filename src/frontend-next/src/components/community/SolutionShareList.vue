<script setup lang="ts">
import { MessageSquare } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import OverflowText from '@/components/common/OverflowText.vue'
import Pager from '@/components/common/Pager.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { Card } from '@/components/ui/card'
import {
  Item,
  ItemActions,
  ItemContent,
  ItemDescription,
  ItemGroup,
  ItemMedia,
  ItemSeparator,
  ItemTitle,
} from '@/components/ui/item'
import { Skeleton } from '@/components/ui/skeleton'
import { formatDate } from '@/utils/format'
import type { SolutionSummary } from '@/types'

defineProps<{
  solutions: SolutionSummary[]
  loading: boolean
  page: number
  pageSize: number
  total: number
  emptyText: string
  hideScrollbar?: boolean
}>()

const emit = defineEmits<{ open: [solution: SolutionSummary]; 'update:page': [page: number] }>()
const { t } = useI18n()
</script>

<template>
  <Card class="flex min-h-0 flex-1 flex-col overflow-hidden p-0">
    <div v-if="loading" class="flex flex-col gap-4 p-4">
      <div v-for="index in 5" :key="index" class="flex items-start gap-3">
        <Skeleton class="size-10 shrink-0 rounded-full" />
        <div class="min-w-0 flex-1 space-y-2">
          <Skeleton class="h-4 w-1/2" />
          <Skeleton class="h-3 w-full" />
          <Skeleton class="h-3 w-2/5" />
        </div>
      </div>
    </div>

    <div v-else-if="!solutions.length" class="grid min-h-0 flex-1 place-items-center p-6">
      <EmptyState
        :text="emptyText"
      />
    </div>

    <div v-else class="min-h-0 flex-1 overflow-y-auto" :class="{ 'scrollbar-none': hideScrollbar }">
      <ItemGroup>
        <template v-for="(solution, index) in solutions" :key="solution.id">
          <Item
            class="cursor-pointer flex-nowrap gap-3 rounded-none px-4 py-3.5 hover:bg-muted/40 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
            role="button"
            tabindex="0"
            @click="emit('open', solution)"
            @keydown.enter.self.prevent="emit('open', solution)"
            @keydown.space.self.prevent="emit('open', solution)"
          >
            <ItemMedia>
              <UserProfileLink :user-id="solution.author.id" :nickname="solution.author.nickname" class="shrink-0">
                <BaseAvatar
                  kind="user"
                  :src="solution.author.avatar_url"
                  :name="solution.author.nickname"
                  :size="40"
                />
              </UserProfileLink>
            </ItemMedia>
            <ItemContent class="min-w-0 gap-1">
              <div class="flex min-w-0 items-center gap-2">
                <ItemTitle
                  class="w-auto min-w-0 flex-1 truncate text-[14px] font-semibold"
                >
                  <OverflowText class="flex-1" :text="solution.title" :focusable="false" />
                </ItemTitle>
                <ToneBadge
                  v-if="solution.status === 'removed'"
                  tone="default"
                  :label="t('problems.solutions.status.removed')"
                  class="shrink-0"
                />
              </div>
              <ItemDescription class="text-[12.5px]">
                <OverflowText :text="solution.excerpt || t('problems.solutions.noExcerpt')" :focusable="false" />
              </ItemDescription>
              <div
                class="flex items-center gap-1.5 text-[11.5px] text-muted-foreground"
              >
                <UserProfileLink
                  :user-id="solution.author.id"
                  :nickname="solution.author.nickname"
                  class="min-w-0 truncate transition-colors hover:text-primary"
                />
                <span aria-hidden="true">·</span>
                <span class="shrink-0 tabular-nums">
                  {{ formatDate(solution.updated_at) }}
                </span>
              </div>
            </ItemContent>
            <ItemActions class="shrink-0">
              <span
                class="flex items-center gap-1 text-[12px] tabular-nums text-muted-foreground"
              >
                <MessageSquare class="size-3.5" />
                {{ solution.comment_count }}
              </span>
            </ItemActions>
          </Item>
          <ItemSeparator v-if="index < solutions.length - 1" />
        </template>
      </ItemGroup>
    </div>
  </Card>

  <div class="shrink-0 px-1">
    <Pager
      :page="page"
      :page-size="pageSize"
      :total="total"
      @update:page="emit('update:page', $event)"
    >
      <template #left>
        <span class="tabular-nums">{{ t('app.totalItems', { count: total }) }}</span>
      </template>
    </Pager>
  </div>
</template>
