<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { inbox } from '@/api/inbox'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { message } from '@/utils/feedback'
import { failure, refreshCounts } from '@/views/inbox/poll'
import PageShell from '@/components/common/PageShell.vue'
import { Eye, Inbox, Megaphone, Send, Users, Info, Loader2 } from '@lucide/vue'
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  CardDescription,
  CardFooter,
} from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'

const { t } = useI18n()
const preview = ref(false)
const busy = ref(false)
const title = ref('')
const content = ref('')
function toggle(value: boolean) {
  if (!busy.value && (!value || (title.value.trim() && content.value.trim()))) preview.value = value
}
async function publish() {
  if (busy.value || !preview.value || !title.value.trim() || !content.value.trim()) return
  busy.value = true
  try {
    await inbox.publish(title.value.trim(), content.value.trim())
    preview.value = false
    title.value = ''
    content.value = ''
    message.success(t('inbox.published'))
    void refreshCounts()
  } catch (e) {
    failure(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <PageShell :title="t('inbox.publish')" width="narrow">
    <div class="grid items-start gap-5 lg:grid-cols-[minmax(0,1.7fr)_minmax(20rem,1fr)]">
      <Card class="min-w-0 rounded-xl shadow-sm">
        <CardHeader>
          <CardTitle class="text-base">{{ t('inbox.compose') }}</CardTitle>
          <CardDescription>{{ t('inbox.composeHint') }}</CardDescription>
        </CardHeader>
        <form @submit.prevent="toggle(true)">
          <CardContent class="space-y-6">
            <div class="space-y-2.5">
              <div class="flex items-center justify-between">
                <Label for="announcement-title">{{ t('inbox.titleLabel') }}</Label>
                <span class="text-xs tabular-nums text-muted-foreground"
                  >{{ title.length }} / 120</span
                >
              </div>
              <Input
                id="announcement-title"
                v-model="title"
                required
                maxlength="120"
                :placeholder="t('inbox.subject')"
              />
            </div>
            <div class="space-y-2.5">
              <div class="flex items-center justify-between">
                <Label for="announcement-body">{{ t('inbox.bodyLabel') }}</Label>
                <span class="text-xs tabular-nums text-muted-foreground"
                  >{{ content.length }} / 4000</span
                >
              </div>
              <Textarea
                id="announcement-body"
                v-model="content"
                required
                maxlength="4000"
                class="min-h-60 max-h-[54vh] resize-y px-3 py-3 leading-6 lg:min-h-72"
                :placeholder="t('inbox.body')"
              />
            </div>
          </CardContent>
          <Separator />
          <CardFooter class="flex-wrap justify-between gap-3 py-4">
            <span class="flex items-center gap-1.5 text-xs text-muted-foreground"
              ><Info class="size-3.5" />{{ t('inbox.noRecall') }}</span
            >
            <Button type="submit" :disabled="!title.trim() || !content.trim() || busy"
              ><Eye class="size-4" />{{ t('inbox.preview') }}</Button
            >
          </CardFooter>
        </form>
      </Card>
      <aside class="min-w-0 space-y-5">
        <Card class="rounded-xl shadow-sm">
          <CardHeader
            ><CardTitle class="text-base">{{ t('inbox.delivery') }}</CardTitle></CardHeader
          >
          <CardContent class="space-y-4 text-sm">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="flex items-center gap-2 text-muted-foreground"
                ><Users class="size-4" />{{ t('inbox.recipients') }}</span
              >
              <Badge variant="secondary">{{ t('inbox.audienceLabel') }}</Badge>
            </div>
            <Separator />
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="flex items-center gap-2 text-muted-foreground"
                ><Inbox class="size-4" />{{ t('inbox.destination') }}</span
              >
              <span class="font-medium">{{ t('inbox.title') }} / {{ t('inbox.system') }}</span>
            </div>
          </CardContent>
        </Card>
        <Card class="rounded-xl shadow-sm">
          <CardHeader
            ><CardTitle class="text-base">{{ t('inbox.livePreview') }}</CardTitle></CardHeader
          >
          <CardContent>
            <div class="flex gap-3 rounded-lg border bg-muted/30 p-4">
              <div
                class="flex size-9 shrink-0 items-center justify-center rounded-full border bg-background"
              >
                <Megaphone class="size-4" />
              </div>
              <div class="min-w-0 flex-1 space-y-2 text-sm [overflow-wrap:anywhere]">
                <h3 class="font-semibold">{{ title.trim() || t('inbox.noticeName') }}</h3>
                <p
                  class="max-h-64 overflow-auto whitespace-pre-wrap leading-6"
                  :class="{ 'text-muted-foreground': !content.trim() }"
                >
                  {{ content.trim() || t('inbox.previewHint') }}
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
      </aside>
    </div>
    <Dialog :open="preview" @update:open="toggle">
      <DialogContent class="max-h-[90dvh] overflow-auto">
        <DialogHeader>
          <DialogTitle>{{ t('inbox.preview') }}</DialogTitle>
          <DialogDescription>{{ t('inbox.audience') }}</DialogDescription>
        </DialogHeader>
        <div class="space-y-3 rounded-lg border p-4 text-sm [overflow-wrap:anywhere]">
          <h3 class="font-semibold">{{ title.trim() }}</h3>
          <p class="whitespace-pre-wrap">{{ content.trim() }}</p>
        </div>
        <DialogFooter>
          <Button variant="outline" :disabled="busy" @click="toggle(false)">{{
            t('inbox.edit')
          }}</Button>
          <Button :disabled="busy" @click="publish"
            ><Loader2 v-if="busy" class="size-4 animate-spin" /><Send v-else class="size-4" />{{
              t('inbox.confirmPublish')
            }}</Button
          >
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </PageShell>
</template>
