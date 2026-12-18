<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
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
    <div class="flex min-w-0 flex-1 items-center gap-3">
      <UserProfileLink :user-id="item.id" :nickname="item.nickname" class="shrink-0" tabindex="-1">
        <BaseAvatar :src="item.avatar_url" :name="item.nickname" :size="40" bordered />
      </UserProfileLink>

      <div class="min-w-0 flex-1">
        <div class="flex min-w-0 items-center gap-1.5">
          <UserProfileLink :user-id="item.id" :nickname="item.nickname">
            <OverflowText class="text-[13px] font-medium" :text="item.nickname" :focusable="false" />
          </UserProfileLink>
          <Badge
            v-if="item.is_following && item.is_followed_by"
            variant="secondary"
            class="shrink-0"
          >
            {{ t('social.mutual') }}
          </Badge>
        </div>
        <p class="mt-0.5 text-[12px] text-muted-foreground"><OverflowText :text="item.signature || t('userHome.noSignature')" /></p>
      </div>
    </div>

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