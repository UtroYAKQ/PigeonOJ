<script setup lang="ts">
import BaseAvatar from './BaseAvatar.vue'
import OverflowText from './OverflowText.vue'
import UserProfileLink from './UserProfileLink.vue'

defineProps<{
  userId?: string | null
  nickname?: string | null
  avatarUrl?: string | null
  avatarSize: number
  nameClass?: string
}>()
</script>

<template>
  <div class="flex min-w-0 items-center gap-2">
    <UserProfileLink :user-id="userId" :nickname="nickname" class="shrink-0" tabindex="-1">
      <BaseAvatar :src="avatarUrl" :name="nickname ?? undefined" :size="avatarSize" />
    </UserProfileLink>
    <UserProfileLink :user-id="userId" :nickname="nickname">
      <OverflowText :class="nameClass" :text="nickname || '—'" :focusable="false" />
    </UserProfileLink>
  </div>
</template>
