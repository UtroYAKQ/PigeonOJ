<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import InlineNotice from '@/components/common/InlineNotice.vue'
import MarkdownView from '@/components/common/MarkdownView.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import CommentThread from '@/components/community/CommentThreadAsync'
import type { PlazaPostDetail } from '@/types'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{
  post: Pick<PlazaPostDetail, 'id' | 'title' | 'author' | 'updated_at' | 'status' | 'description'>
  adminMode?: boolean
}>()

const { t } = useI18n()
const removed = computed(() => props.post.status === 'removed')
</script>

<template>
  <div class="space-y-8">
    <header class="flex flex-wrap items-start justify-between gap-3">
      <div class="flex min-w-0 items-start gap-3">
        <UserProfileLink :user-id="post.author.id" :nickname="post.author.nickname" class="shrink-0">
          <BaseAvatar
            kind="user"
            :src="post.author.avatar_url"
            :name="post.author.nickname"
            :size="40"
            class="mt-0.5"
          />
        </UserProfileLink>
        <div class="min-w-0">
          <h1 class="break-words text-[20px] font-semibold leading-tight tracking-tight">
            {{ post.title }}
          </h1>
          <div class="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-muted-foreground">
            <UserProfileLink
              :user-id="post.author.id"
              :nickname="post.author.nickname"
              class="transition-colors hover:text-primary"
            />
            <span aria-hidden="true">·</span>
            <time :datetime="post.updated_at" class="whitespace-nowrap">{{ formatDateTime(post.updated_at) }}</time>
            <slot name="meta-actions" />
            <ToneBadge v-if="removed" tone="default" :label="t('plaza.statusRemoved')" />
          </div>
        </div>
      </div>

      <div v-if="$slots.actions" class="flex flex-wrap items-center gap-2">
        <slot name="actions" />
      </div>
    </header>

    <InlineNotice v-if="removed" tone="warning">
      {{ t('plaza.deleteConfirm') }}
    </InlineNotice>

    <section v-if="post.description">
      <MarkdownView :source="post.description" />
    </section>

    <CommentThread
      target-type="plaza_post"
      :target-id="post.id"
      :disabled="removed && !adminMode"
      :admin-mode="adminMode"
      flat
    />
  </div>
</template>
