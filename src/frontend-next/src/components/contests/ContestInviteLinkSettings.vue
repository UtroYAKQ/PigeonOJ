<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { Copy, Link, Loader2, RotateCw, Trash2 } from '@lucide/vue'

import { createContestInviteLink, revokeContestInviteLink } from '@/api/contests'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { copyToClipboard } from '@/utils/clipboard'
import { confirmDialog, message } from '@/utils/feedback'

const props = defineProps<{ contestId: string }>()
const active = defineModel<boolean>('active', { required: true })
const router = useRouter()
const { t } = useI18n()
const token = ref('')
const busy = ref(false)

const inviteUrl = computed(() => {
  if (!token.value) return ''
  const path = router.resolve({ name: 'contest-invite', params: { contestId: props.contestId } }).href
  const url = new URL(path, window.location.origin)
  url.hash = new URLSearchParams({ token: token.value }).toString()
  return url.toString()
})

async function generate(): Promise<void> {
  if (busy.value) return
  busy.value = true
  try {
    if (active.value && !(await confirmDialog({
      title: t('contests.invite.regenerate'),
      content: t('contests.invite.oldLinkHint'),
      positiveText: t('contests.invite.regenerate'),
    }))) return

    const next = await createContestInviteLink(props.contestId)
    token.value = next.token
    active.value = true
  } catch {
    message.error(t('contests.invite.operationFailed'))
  } finally {
    busy.value = false
  }
}

async function revoke(): Promise<void> {
  if (busy.value) return
  busy.value = true
  try {
    if (!(await confirmDialog({
      title: t('contests.invite.revoke'),
      content: t('contests.invite.oldLinkHint'),
      positiveText: t('contests.invite.revoke'),
      danger: true,
    }))) return

    await revokeContestInviteLink(props.contestId)
    token.value = ''
    active.value = false
    message.success(t('common.success'))
  } catch {
    message.error(t('contests.invite.operationFailed'))
  } finally {
    busy.value = false
  }
}

async function copy(): Promise<void> {
  if (await copyToClipboard(inviteUrl.value)) message.success(t('contests.invite.copied'))
  else message.warning(t('contests.invite.copyManually'))
}
</script>

<template>
  <section class="min-w-0 border-t border-border pt-6">
    <h2 class="text-lg font-medium">{{ t('contests.invite.link') }}</h2>
    <p class="mt-1 text-sm leading-5 text-muted-foreground">
      {{ t('contests.invite.oldLinkHint') }}
    </p>
    <p v-if="active && !inviteUrl" class="mt-2 text-sm text-muted-foreground">
      {{ t('contests.invite.activeHint') }}
    </p>

    <div v-if="inviteUrl" class="mt-4 flex min-w-0 flex-wrap gap-2">
      <Input
        :model-value="inviteUrl"
        :aria-label="t('contests.invite.link')"
        readonly
        class="min-w-0 grow basis-56 font-mono text-xs"
        @focus="(event: FocusEvent) => (event.target as HTMLInputElement).select()"
      />
      <Button type="button" variant="outline" :disabled="busy" @click="copy">
        <Copy class="size-4" />
        {{ t('contests.invite.copy') }}
      </Button>
    </div>

    <div class="mt-4 flex flex-wrap gap-2">
      <Button type="button" variant="outline" :disabled="busy" @click="generate">
        <Loader2 v-if="busy" class="size-4 animate-spin" />
        <RotateCw v-else-if="active" class="size-4" />
        <Link v-else class="size-4" />
        {{ t(active ? 'contests.invite.regenerate' : 'contests.invite.generate') }}
      </Button>
      <Button v-if="active" type="button" variant="outline" :disabled="busy" @click="revoke">
        <Trash2 class="size-4" />
        {{ t('contests.invite.revoke') }}
      </Button>
    </div>
  </section>
</template>
