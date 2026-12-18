<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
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
import LineList from '@/components/common/LineList.vue'
import { failure } from './poll'
const { t } = useI18n()
const settings = ref<Settings>()
const blocked = ref<Person[]>([])
const page = ref(1)
const pageSize = 20
const paged = computed(() =>
  blocked.value.slice((page.value - 1) * pageSize, page.value * pageSize),
)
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
  page.value = 1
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
    page.value = Math.min(page.value, Math.max(1, Math.ceil(blocked.value.length / pageSize)))
  } catch (e) {
    failure(e)
  }
}
</script>
<template>
  <div v-if="settings" class="min-h-0 flex-1 overflow-y-auto pb-4 pr-1 lg:overflow-hidden">
    <div
      class="grid items-start gap-5 lg:h-full lg:min-h-0 lg:grid-cols-[minmax(0,1.6fr)_minmax(18rem,1fr)] lg:items-stretch"
    >
      <Card class="flex min-h-0 flex-col overflow-hidden rounded-xl shadow-sm">
        <form class="flex min-h-0 flex-1 flex-col" @submit.prevent="save">
          <div class="min-h-0 flex-1 overflow-y-auto">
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
          </div>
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
      <Card class="flex min-h-0 flex-col overflow-hidden rounded-xl shadow-sm">
        <CardHeader>
          <CardTitle class="flex items-center gap-2 text-base"
            ><UserRoundX class="size-4" />{{ t('inbox.blocks')
            }}<Badge variant="secondary" class="ml-auto">{{ blocked.length }}</Badge></CardTitle
          >
          <CardDescription>{{ t('inbox.blockHint') }}</CardDescription>
        </CardHeader>
        <CardContent class="flex min-h-0 flex-1 flex-col">
          <LineList
            :items="paged"
            :page="page"
            :page-size="pageSize"
            :total="blocked.length"
            :show-pager="blocked.length > pageSize"
            :show-size-picker="false"
            :empty-text="t('inbox.noBlocks')"
            :get-key="(u: Person) => u.id"
            @update:page="page = $event"
          >
            <template #item="{ item: u }">
              <div class="flex items-center gap-2.5 py-3">
                <BaseAvatar :src="u.avatar_url" :name="u.nickname" :size="32" />
                <OverflowText class="min-w-0 flex-1 truncate text-sm font-medium" :text="u.nickname || '—'" />
                <Button size="sm" variant="outline" @click="unblock(u.id)">{{
                  t('inbox.unblock')
                }}</Button>
              </div>
            </template>
          </LineList>
        </CardContent>
      </Card>
    </div>
  </div>
  <div
    v-else-if="loading"
    role="status"
    aria-busy="true"
    class="min-h-0 flex-1 overflow-y-auto pb-4 pr-1 lg:overflow-hidden"
  >
    <span class="sr-only">{{ t('common.loading') }}</span>
    <div
      class="grid items-start gap-5 lg:h-full lg:min-h-0 lg:grid-cols-[minmax(0,1.6fr)_minmax(18rem,1fr)] lg:items-stretch"
    >
      <Card class="flex min-h-0 flex-col overflow-hidden rounded-xl shadow-sm">
        <div class="flex min-h-0 flex-1 flex-col">
          <div class="min-h-0 flex-1 overflow-y-auto">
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
                  <span class="flex-1 text-sm leading-snug">{{ t(`inbox.notify.${key}`) }}</span>
                  <Skeleton class="h-5 w-9 shrink-0 rounded-full" />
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
              <div class="space-y-2">
                <div
                  v-for="mode in modes"
                  :key="mode.id"
                  class="flex items-center gap-3 rounded-lg border p-3.5"
                >
                  <component :is="mode.icon" class="size-4 shrink-0 text-muted-foreground" />
                  <span class="flex-1 space-y-1 leading-snug">
                    <span class="block">{{ t(`inbox.${mode.id}`) }}</span>
                    <span class="block text-xs text-muted-foreground">{{ t(mode.hint) }}</span>
                  </span>
                  <Skeleton class="size-4 shrink-0 rounded-full" />
                </div>
              </div>
            </CardContent>
          </div>
          <Separator />
          <CardFooter class="flex-wrap justify-end gap-2 py-4">
            <span class="mr-auto flex items-center gap-1.5 text-xs text-muted-foreground"
              ><Loader2 class="size-3.5 animate-spin" />{{ t('common.loading') }}</span
            >
            <Button type="button" disabled>{{ t('inbox.save') }}</Button>
          </CardFooter>
        </div>
      </Card>
      <Card class="flex min-h-0 flex-col overflow-hidden rounded-xl shadow-sm">
        <CardHeader>
          <CardTitle class="flex items-center gap-2 text-base"
            ><UserRoundX class="size-4" />{{ t('inbox.blocks') }}</CardTitle
          >
          <CardDescription>{{ t('inbox.blockHint') }}</CardDescription>
        </CardHeader>
        <CardContent class="flex min-h-0 flex-1 flex-col">
          <div
            class="flex flex-1 flex-col items-center justify-center gap-2.5 py-10 text-sm text-muted-foreground"
          >
            <Loader2 class="size-5 animate-spin" />
            <span>{{ t('common.loading') }}</span>
          </div>
        </CardContent>
      </Card>
    </div>
  </div>
  <div v-else class="list-empty">{{ t('common.loadFailed') }}</div>
</template>
