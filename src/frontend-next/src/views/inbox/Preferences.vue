<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { inbox, type Person, type Settings } from '@/api/inbox'
import { message } from '@/utils/feedback'
import { Button } from '@/components/ui/button'
import { Bell, ShieldCheck, UserRoundX, Globe, UserCheck, Lock, Loader2, Check } from '@lucide/vue'
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  CardDescription,
  CardFooter,
} from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Separator } from '@/components/ui/separator'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import { failure } from './poll'
const { t } = useI18n()
const settings = ref<Settings>()
const blocked = ref<Person[]>([])
const fields = ['solution_comment', 'plaza_comment', 'comment_reply'] as const
const modes = [
  { id: 'all', icon: Globe, hint: 'inbox.fromAll' },
  { id: 'following', icon: UserCheck, hint: 'inbox.fromFollowing' },
  { id: 'none', icon: Lock, hint: 'inbox.fromNone' },
] as const
const saved = ref<Settings>()
const dirty = computed(
  () =>
    settings.value?.receive !== saved.value?.receive ||
    fields.some((k) => settings.value?.[k] !== saved.value?.[k]),
)
function reset() {
  if (saved.value) settings.value = { ...saved.value }
}
const saving = ref(false),
  loading = ref(true)
async function load() {
  loading.value = true
  try {
    ;[settings.value, blocked.value] = await Promise.all([inbox.settings(), inbox.blocks()])
    saved.value = { ...settings.value }
  } catch (e) {
    failure(e)
  } finally {
    loading.value = false
  }
}
onMounted(load)
async function save() {
  if (!settings.value || saving.value || !dirty.value) return
  saving.value = true
  try {
    const snapshot = { ...settings.value }
    await inbox.save(snapshot)
    saved.value = snapshot
    message.success(t('inbox.saved'))
  } catch (e) {
    failure(e)
  } finally {
    saving.value = false
  }
}
async function unblock(id: string) {
  try {
    await inbox.block(id, false)
    blocked.value = blocked.value.filter((u) => u.id !== id)
  } catch (e) {
    failure(e)
  }
}
</script>
<template>
  <div v-if="settings" class="min-h-0 flex-1 overflow-y-auto pb-4 pr-1">
    <div class="grid max-w-6xl items-start gap-5 lg:grid-cols-[minmax(0,1.6fr)_minmax(18rem,1fr)]">
      <Card class="rounded-xl shadow-sm">
        <form @submit.prevent="save">
          <CardHeader>
            <CardTitle class="flex items-center gap-2 text-base"
              ><Bell class="size-4" />{{ t('inbox.events') }}</CardTitle
            >
            <CardDescription>{{ t('inbox.noticeHint') }}</CardDescription>
          </CardHeader>
          <CardContent class="space-y-4">
            <template v-for="(key, i) in fields" :key="key">
              <Separator v-if="i" />
              <div class="flex items-center justify-between gap-4">
                <Label :for="key" class="flex-1 cursor-pointer leading-snug">{{
                  t(`inbox.notify.${key}`)
                }}</Label>
                <Switch :id="key" v-model="settings[key]" :disabled="saving" />
              </div>
            </template>
          </CardContent>
          <Separator />
          <CardHeader>
            <CardTitle class="flex items-center gap-2 text-base"
              ><ShieldCheck class="size-4" />{{ t('inbox.privacy') }}</CardTitle
            >
            <CardDescription>{{ t('inbox.who') }}</CardDescription>
          </CardHeader>
          <CardContent>
            <RadioGroup
              v-model="settings.receive"
              :disabled="saving"
              :aria-label="t('inbox.who')"
              class="gap-2"
            >
              <Label
                v-for="mode in modes"
                :key="mode.id"
                :for="'receive-' + mode.id"
                class="cursor-pointer gap-3 rounded-lg border p-3.5 transition-colors"
                :class="
                  settings.receive === mode.id
                    ? 'border-primary/50 bg-primary/5'
                    : 'hover:bg-muted/50'
                "
              >
                <component :is="mode.icon" class="size-4 shrink-0 text-muted-foreground" />
                <span class="flex-1 space-y-1 leading-snug">
                  <span class="block">{{ t(`inbox.${mode.id}`) }}</span>
                  <span class="block text-xs font-normal text-muted-foreground">{{
                    t(mode.hint)
                  }}</span>
                </span>
                <RadioGroupItem :id="'receive-' + mode.id" :value="mode.id" />
              </Label>
            </RadioGroup>
          </CardContent>
          <Separator />
          <CardFooter class="flex-wrap justify-end gap-2 py-4">
            <span class="mr-auto flex items-center gap-1.5 text-xs text-muted-foreground"
              ><Check v-if="!dirty" class="size-3.5" />{{
                t(dirty ? 'inbox.unsaved' : 'inbox.noChanges')
              }}</span
            >
            <Button v-if="dirty" type="button" variant="ghost" :disabled="saving" @click="reset">{{
              t('inbox.reset')
            }}</Button>
            <Button type="submit" :disabled="!dirty || saving"
              ><Loader2 v-if="saving" class="size-4 animate-spin" />{{ t('inbox.save') }}</Button
            >
          </CardFooter>
        </form>
      </Card>
      <Card class="rounded-xl shadow-sm">
        <CardHeader>
          <CardTitle class="flex items-center gap-2 text-base"
            ><UserRoundX class="size-4" />{{ t('inbox.blocks')
            }}<Badge variant="secondary" class="ml-auto">{{ blocked.length }}</Badge></CardTitle
          >
          <CardDescription>{{ t('inbox.blockHint') }}</CardDescription>
        </CardHeader>
        <CardContent>
          <div
            v-if="!blocked.length"
            class="list-empty rounded-lg border border-dashed py-9 text-sm text-muted-foreground"
          >
            {{ t('inbox.noBlocks') }}
          </div>
          <template v-for="(u, i) in blocked" :key="u.id">
            <Separator v-if="i" class="my-3" />
            <div class="flex items-center gap-2.5">
              <BaseAvatar :src="u.avatar_url" :name="u.nickname" :size="32" />
              <span class="min-w-0 flex-1 truncate text-sm font-medium">{{
                u.nickname || '—'
              }}</span>
              <Button size="sm" variant="outline" @click="unblock(u.id)">{{
                t('inbox.unblock')
              }}</Button>
            </div>
          </template>
        </CardContent>
      </Card>
    </div>
  </div>
  <Skeleton v-else-if="loading" class="h-60 w-full max-w-3xl rounded-xl" />
  <div v-else class="list-empty">{{ t('common.loadFailed') }}</div>
</template>
