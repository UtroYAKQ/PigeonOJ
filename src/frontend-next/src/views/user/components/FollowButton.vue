<script setup lang="ts">
import { TooltipHint } from '@/components/ui/tooltip'
/** 关注 / 已关注 / 回关按钮：统一承载社交列表与搜索弹窗的关注动作。 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2, UserCheck, UserPlus } from '@lucide/vue'

import { followUser, unfollowUser } from '@/api/users'
import { Button } from '@/components/ui/button'
import { message } from '@/utils/feedback'
import type { FollowState } from '@/types'

defineOptions({ inheritAttrs: false })

const props = withDefaults(
  defineProps<{
    userId: string
    isFollowing: boolean
    isFollowedBy?: boolean
    size?: 'xs' | 'sm'
  }>(),
  { isFollowedBy: false, size: 'sm' },
)

const emit = defineEmits<{
  change: [state: FollowState]
}>()

const { t } = useI18n()

const following = ref(props.isFollowing)
const followedBy = ref(props.isFollowedBy)
const pending = ref(false)

watch(
  () => props.isFollowing,
  (value) => {
    following.value = value
  },
)
watch(
  () => props.isFollowedBy,
  (value) => {
    followedBy.value = value
  },
)

const label = computed(() => {
  if (following.value) return t('social.followingAction')
  return followedBy.value ? t('social.followBack') : t('social.follow')
})

async function toggle(): Promise<void> {
  if (pending.value) return
  pending.value = true
  try {
    const state = following.value
      ? await unfollowUser(props.userId)
      : await followUser(props.userId)
    following.value = state.is_following
    followedBy.value = state.is_followed_by
    emit('change', state)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <TooltipHint :text="following ? t('social.unfollow') : label">
    <Button
      v-bind="$attrs"
      type="button"
      :size="size"
      :variant="following ? 'secondary' : 'default'"
      :disabled="pending"
      :aria-pressed="following"
      class="min-w-[62px]"
      @click.stop="toggle"
    >
      <Loader2 v-if="pending" class="size-3.5 animate-spin" />
      <UserCheck v-else-if="following" class="size-3.5" />
      <UserPlus v-else class="size-3.5" />
      {{ label }}
    </Button>
  </TooltipHint>
</template>
