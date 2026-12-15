<script setup lang="ts">
import UserProfileLink from '@/components/common/UserProfileLink.vue'
/**
 * 广场内容展示（管理台广场详情 / 举报详情共用）：元信息 + 说明 + 评论治理。
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import MarkdownView from '@/components/common/MarkdownView.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import CommentThread from '@/components/community/CommentThreadAsync'
import { formatDateTime } from '@/utils/format'
import type { AdminPlazaPostDetail } from '@/types'

const props = withDefaults(
  defineProps<{
    share: AdminPlazaPostDetail
    showComments?: boolean
  }>(),
  // Boolean prop 未传时 Vue 会默认 false，这里必须显式声明默认值
  { showComments: true },
)

const { t } = useI18n()


const statusLabel = computed(() =>
  props.share.status === 'published' ? t('plaza.statusPublished') : t('plaza.statusRemoved'),
)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-muted-foreground">
      <UserProfileLink :user-id="share.author.id" :nickname="share.author.nickname" class="shrink-0">
        <BaseAvatar :src="share.author.avatar_url" :name="share.author.nickname" :size="22" />
        <span class="text-foreground">{{ share.author.nickname }}</span>
      </UserProfileLink>
      <span aria-hidden="true">·</span>
      <span>{{ formatDateTime(share.updated_at) }}</span>
      <ToneBadge
        :tone="share.status === 'published' ? 'success' : 'default'"
        :label="statusLabel"
      />
    </div>

    <section v-if="share.description">
      <h2 class="text-lg font-medium">{{ t('plaza.description') }}</h2>
      <div class="my-5 h-px bg-border" role="separator" />
      <MarkdownView :source="share.description" />
    </section>

    <CommentThread
      v-if="showComments"
      target-type="plaza_post"
      :target-id="share.id"
      admin-mode
      flat
    />
  </div>
</template>