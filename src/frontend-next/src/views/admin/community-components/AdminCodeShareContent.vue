<script setup lang="ts">
/**
 * 代码分享内容展示（管理台代码分享详情 / 举报详情共用）：元信息 + 说明 + 完整代码 + 评论治理。
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import CodeBlockView from '@/components/common/CodeBlockView.vue'
import MarkdownView from '@/components/common/MarkdownView.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import CommentThread from '@/components/community/CommentThread.vue'
import { languageOptions } from '@/constants/languages'
import { formatDateTime } from '@/utils/format'
import type { AdminCodeShareDetail } from '@/types'

const props = withDefaults(
  defineProps<{
    share: AdminCodeShareDetail
    showComments?: boolean
  }>(),
  // Boolean prop 未传时 Vue 会默认 false，这里必须显式声明默认值
  { showComments: true },
)

const { t } = useI18n()

const languageLabel = computed(
  () => languageOptions.find((item) => item.value === props.share.language)?.label ?? props.share.language,
)

const statusLabel = computed(() =>
  props.share.status === 'published' ? t('codes.statusPublished') : t('codes.statusRemoved'),
)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-muted-foreground">
      <BaseAvatar :src="share.author.avatar_url" :name="share.author.nickname" :size="22" />
      <span class="text-foreground">{{ share.author.nickname }}</span>
      <span aria-hidden="true">·</span>
      <span>{{ formatDateTime(share.updated_at) }}</span>
      <ToneBadge tone="info" :label="languageLabel" />
      <ToneBadge
        :tone="share.status === 'published' ? 'success' : 'default'"
        :label="statusLabel"
      />
    </div>

    <section v-if="share.description">
      <h2 class="text-lg font-medium">{{ t('codes.description') }}</h2>
      <div class="my-5 h-px bg-border" role="separator" />
      <MarkdownView :source="share.description" />
    </section>

    <section>
      <h2 class="text-lg font-medium">{{ t('codes.codeLabel') }}</h2>
      <div class="my-5 h-px bg-border" role="separator" />
      <CodeBlockView :code="share.code" :language="share.language" :title="languageLabel" />
    </section>

    <CommentThread
      v-if="showComments"
      target-type="code_share"
      :target-id="share.id"
      admin-mode
      flat
    />
  </div>
</template>