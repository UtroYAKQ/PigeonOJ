<script setup lang="ts">
import UserProfileLink from '@/components/common/UserProfileLink.vue'
/**
 * 题解内容展示（管理台题解详情 / 举报详情共用）：元信息 + 正文 + 评论治理。
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import MarkdownView from '@/components/common/MarkdownView.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import CommentThread from '@/components/community/CommentThreadAsync'
import { formatDateTime } from '@/utils/format'
import type { AdminSolutionDetail } from '@/types'

const props = withDefaults(
  defineProps<{
    solution: AdminSolutionDetail
    showComments?: boolean
  }>(),
  { showComments: true },
)

const { t } = useI18n()

const statusLabel = computed(() =>
  props.solution.status === 'published'
    ? t('problems.solutions.status.published')
    : t('problems.solutions.status.removed'),
)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-muted-foreground">
      <UserProfileLink :user-id="solution.author.id" :nickname="solution.author.nickname" class="shrink-0">
        <BaseAvatar
          :src="solution.author.avatar_url"
          :name="solution.author.nickname"
          :size="22"
        />
        <span class="text-foreground">{{ solution.author.nickname }}</span>
      </UserProfileLink>
      <span aria-hidden="true">·</span>
      <span>{{ solution.problem.title }}</span>
      <span aria-hidden="true">·</span>
      <span>{{ formatDateTime(solution.updated_at) }}</span>
      <ToneBadge
        :tone="solution.status === 'published' ? 'success' : 'default'"
        :label="statusLabel"
      />
    </div>

    <section>
      <h2 class="text-lg font-medium">{{ t('admin.solutions.content') }}</h2>
      <div class="my-5 h-px bg-border" role="separator" />
      <MarkdownView :source="solution.content" />
    </section>

    <CommentThread
      v-if="showComments"
      target-type="solution"
      :target-id="solution.id"
      admin-mode
      flat
    />
  </div>
</template>