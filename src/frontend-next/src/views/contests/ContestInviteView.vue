<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { Loader2 } from '@lucide/vue'

import { redeemContestInviteLink } from '@/api/contests'
import AuthLayout from '@/components/auth/AuthLayout.vue'
import { Button } from '@/components/ui/button'
import { useUserStore } from '@/stores/user'
import { contestInviteToken, rememberContestInvite, takeContestInvite } from './contest-invite'

const route = useRoute()
const router = useRouter()
const user = useUserStore()
const { t } = useI18n()
const state = ref<'loading' | 'login' | 'invalid' | 'no-storage'>('loading')
let pendingToken: string | null = null
let generation = 0

onBeforeUnmount(() => {
  ++generation
  pendingToken = null
})

watch(() => route.params.contestId, async (rawId) => {
  if (typeof rawId !== 'string') return
  const contestId = rawId
  const current = ++generation
  state.value = 'loading'
  pendingToken = null

  const directToken = contestInviteToken(route.hash)
  if (route.hash || Object.keys(route.query).length) {
    await router.replace({ name: 'contest-invite', params: { contestId } })
  }
  if (current !== generation) return

  // The global guard initializes authentication before entering this public route.
  const restoredToken = user.isLoggedIn ? takeContestInvite(contestId) : null
  const token = directToken ?? restoredToken
  if (!token) {
    state.value = 'invalid'
    return
  }
  if (!user.isLoggedIn) {
    pendingToken = token
    state.value = 'login'
    return
  }

  try {
    const outcome = await redeemContestInviteLink(contestId, token)
    if (current !== generation) return
    if (outcome.contest_type === 'public') {
      await router.replace({ name: 'contest-detail', params: { id: contestId } })
    } else if (outcome.team_id) {
      await router.replace({
        name: 'team-contest-detail',
        params: { teamId: outcome.team_id, cid: contestId },
      })
    } else {
      state.value = 'invalid'
    }
  } catch {
    if (current === generation) state.value = 'invalid'
  }
}, { immediate: true })

function goToLogin(): void {
  const contestId = route.params.contestId
  if (typeof contestId !== 'string' || !pendingToken) return
  if (!rememberContestInvite(contestId, pendingToken)) {
    state.value = 'no-storage'
    return
  }
  pendingToken = null
  // Never include the fragment/token in the query or login destination.
  void router.replace({ name: 'login', query: { redirect: route.path } })
}
</script>

<template>
  <AuthLayout :title="t('contests.invite.title')">
    <div class="mt-6 space-y-4">
      <p v-if="state === 'loading'" class="flex gap-2 text-sm text-muted-foreground" role="status">
        <Loader2 class="size-4 animate-spin" />
        {{ t('contests.invite.opening') }}
      </p>
      <template v-else-if="state === 'login'">
        <p class="text-sm text-muted-foreground">{{ t('contests.invite.signInHint') }}</p>
        <Button type="button" @click="goToLogin">{{ t('user.login') }}</Button>
      </template>
      <template v-else>
        <p class="text-sm text-muted-foreground" role="status">
          {{ t(state === 'no-storage' ? 'contests.invite.noStorage' : 'contests.invite.invalid') }}
        </p>
        <Button type="button" variant="outline" @click="router.replace('/contests/list')">
          {{ t('nav.contests') }}
        </Button>
      </template>
    </div>
  </AuthLayout>
</template>
