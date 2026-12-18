<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Building2, CalendarDays, Mail, UserPlus, Users } from '@lucide/vue'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import { Card, CardContent, CardFooter } from '@/components/ui/card'
import { Separator } from '@/components/ui/separator'
import { formatDateTime } from '@/utils/format'
import type { FollowState, UserPublicProfile } from '@/types'
import { Button } from '@/components/ui/button'
import FollowButton from './FollowButton.vue'

const props = defineProps<{ profile: UserPublicProfile }>()

const { t } = useI18n()

const followers = ref(props.profile.followers_count)
const following = ref(props.profile.following_count)
const isFollowing = ref(props.profile.is_following)
const isFollowedBy = ref(props.profile.is_followed_by)

watch(
  () => props.profile,
  (profile) => {
    followers.value = profile.followers_count
    following.value = profile.following_count
    isFollowing.value = profile.is_following
    isFollowedBy.value = profile.is_followed_by
  },
)

function onFollowChange(state: FollowState): void {
  isFollowing.value = state.is_following
  isFollowedBy.value = state.is_followed_by
  followers.value = state.followers_count
  following.value = state.following_count
}
</script>

<template>
  <Card class="flex h-full flex-col">
    <CardContent class="flex flex-col items-center gap-3 pt-6 text-center">
      <BaseAvatar :src="profile.avatar_url" :name="profile.nickname" :size="64" bordered />

      <div class="w-full space-y-1">
        <OverflowText class="block truncate text-base font-semibold" :text="profile.nickname" />
        <p class="text-sm text-muted-foreground"><OverflowText :text="profile.signature || t('userHome.noSignature')" /></p>
      </div>

      <div v-if="!profile.is_self" class="grid w-full grid-cols-2 gap-2">
        <FollowButton
          :user-id="profile.id"
          :is-following="isFollowing"
          :is-followed-by="isFollowedBy"
          class="w-full px-1.5"
          @change="onFollowChange"
        />
        <Button size="sm" variant="secondary" class="w-full px-1.5" as-child>
          <RouterLink :to="{ path: '/inbox', query: { tab: 'chat', peer: profile.id } }">
            <Mail class="size-3.5" />
            {{ t('inbox.write') }}
          </RouterLink>
        </Button>
      </div>
    </CardContent>

    <Separator />

    <CardContent class="flex-1 py-4">
      <dl class="space-y-1">
        <div
          class="flex items-center justify-between rounded-md px-2 py-1.5 text-[12.5px] transition-colors hover:bg-muted/50"
        >
          <dt class="flex items-center gap-2 text-muted-foreground">
            <UserPlus class="size-3.5" :stroke-width="1.8" />
            {{ t('userProfile.following') }}
          </dt>
          <dd class="font-semibold tabular-nums">{{ following }}</dd>
        </div>
        <div
          class="flex items-center justify-between rounded-md px-2 py-1.5 text-[12.5px] transition-colors hover:bg-muted/50"
        >
          <dt class="flex items-center gap-2 text-muted-foreground">
            <Users class="size-3.5" :stroke-width="1.8" />
            {{ t('userProfile.followers') }}
          </dt>
          <dd class="font-semibold tabular-nums">{{ followers }}</dd>
        </div>
      </dl>
    </CardContent>

    <Separator />

    <CardFooter class="mt-auto flex-col items-start gap-1 py-4 text-[11.5px] text-muted-foreground">
      <p v-if="profile.affiliation" class="flex w-full items-start gap-1.5">
        <Building2 class="mt-px size-3.5 shrink-0" :stroke-width="1.8" aria-hidden="true" />
        <span class="sr-only">{{ t('profile.affiliation') }}：</span>
        <span class="min-w-0 [overflow-wrap:anywhere]">{{ profile.affiliation }}</span>
      </p>
      <p class="flex items-center gap-1.5">
        <CalendarDays class="size-3.5 shrink-0" :stroke-width="1.8" />
        {{ t('userProfile.joinedAt') }} · {{ formatDateTime(profile.created_at) }}
      </p>
    </CardFooter>
  </Card>
</template>