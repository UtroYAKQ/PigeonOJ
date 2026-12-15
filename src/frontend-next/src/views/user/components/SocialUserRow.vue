<script setup lang="ts">
import UserProfileLink from '@/components/common/UserProfileLink.vue'
/** 社交用户行：头像 / 昵称 / 签名 / 互关标识 / 关注按钮，列表与搜索弹窗共用。 */
import { useI18n } from 'vue-i18n'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import { Badge } from '@/components/ui/badge'
import { formatDate } from '@/utils/format'
import type { FollowState, UserSocialItem } from '@/types'
import FollowButton from './FollowButton.vue'

const props = withDefaults(
  defineProps<{
    item: UserSocialItem
    showFollowedAt?: boolean
  }>(),
  { showFollowedAt: false },
)

const emit = defineEmits<{
  change: [item: UserSocialItem, state: FollowState]
}>()

const { t } = useI18n()

function onFollowChange(state: FollowState): void {
  emit('change', props.item, state)
}
</script>

<template>
  <div
    class="flex min-w-0 items-center gap-3 px-3 py-3 transition-colors hover:bg-muted/40 sm:px-4"
  >
    <UserProfileLink
      :user-id="item.id"
      :nickname="item.nickname"
      class="flex min-w-0 flex-1 items-center gap-3 rounded-sm outline-none focus-visible:ring-1 focus-visible:ring-ring"
    >
      <BaseAvatar :src="item.avatar_url" :name="item.nickname" :size="40" bordered />

      <div class="min-w-0 flex-1">
        <div class="flex min-w-0 items-center gap-1.5">
          <span class="truncate text-[13px] font-medium">{{ item.nickname }}</span>
          <Badge
            v-if="item.is_following && item.is_followed_by"
            variant="secondary"
            class="shrink-0"
          >
            {{ t('social.mutual') }}
          </Badge>
        </div>
        <p class="mt-0.5 truncate text-[12px] text-muted-foreground">
          {{ item.signature || t('userHome.noSignature') }}
        </p>
      </div>
    </UserProfileLink>

    <span
      v-if="showFollowedAt && item.followed_at"
      class="hidden shrink-0 text-[11.5px] text-muted-foreground md:block"
    >
      {{ t('social.followedAt', { date: formatDate(item.followed_at) }) }}
    </span>

    <FollowButton
      :user-id="item.id"
      :is-following="item.is_following"
      :is-followed-by="item.is_followed_by"
      @change="onFollowChange"
    />
  </div>
</template>