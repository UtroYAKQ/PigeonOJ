<script setup lang="ts">
import { ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { inbox } from '@/api/inbox'
import PageShell from '@/components/common/PageShell.vue'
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
import { Eye, Megaphone, Send, Info, Loader2 } from '@lucide/vue'
import { Label } from '@/components/ui/label'

const { t } = useI18n()
const formId = useId()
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
  <PageShell
    :title="t('inbox.publish')"
    :description="t('inbox.composeHint')"
    fill
    class="overflow-hidden"
  >
    <template #actions>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-3">
        <span class="flex items-center gap-1.5 text-xs text-muted-foreground"
          ><Info class="size-3.5 shrink-0" />{{ t('inbox.noRecall') }}</span
        >
        <Button type="submit" :form="formId" :disabled="!title.trim() || !content.trim() || preview || busy">
          <Eye class="size-4" />{{ t('inbox.preview') }}
        </Button>
      </div>
    </template>
    <div
      class="scrollbar-none -mx-1 grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] gap-5 overflow-y-auto overscroll-y-contain px-1 pb-1 pt-1 xl:grid-cols-[minmax(0,1fr)_20rem] xl:gap-8"
    >
      <form :id="formId" class="flex min-w-0 flex-col gap-4" @submit.prevent="toggle(true)">
        <section class="flex flex-1 flex-col gap-4">
          <h2 class="border-b border-border pb-2 text-lg font-medium">{{ t('inbox.compose') }}</h2>
          <div class="grid gap-2">
            <div class="flex items-center justify-between">
              <Label for="announcement-title" class="text-sm font-medium">
                {{ t('inbox.titleLabel') }}
                <span class="text-destructive" aria-hidden="true">*</span>
              </Label>
              <span class="text-[11px] tabular-nums text-muted-foreground"
                >{{ title.length }}/120</span
              >
            </div>
            <Input
              id="announcement-title"
              v-model="title"
              required
              maxlength="120"
              class="h-10 text-sm"
              :placeholder="t('inbox.subject')"
            />
          </div>
          <div class="flex flex-1 flex-col gap-2">
            <div class="flex items-center justify-between">
              <Label for="announcement-body" class="text-sm font-medium">
                {{ t('inbox.bodyLabel') }}
                <span class="text-destructive" aria-hidden="true">*</span>
              </Label>
              <span class="text-[11px] tabular-nums text-muted-foreground"
                >{{ content.length }}/4000</span
              >
            </div>
            <Textarea
              id="announcement-body"
              v-model="content"
              required
              maxlength="4000"
              class="scrollbar-none min-h-44 flex-1 resize-none overflow-y-auto overscroll-y-contain px-3 py-3 text-sm leading-6 field-sizing-fixed"
              :placeholder="t('inbox.body')"
            />
          </div>
        </section>
      </form>
      <aside
        class="min-w-0 space-y-5 border-t border-border pt-4 xl:border-l xl:border-t-0 xl:pl-6 xl:pt-0"
      >
        <section>
          <h2 class="border-b border-border pb-2 text-lg font-medium">{{ t('inbox.delivery') }}</h2>
          <dl class="mt-3 space-y-2 text-sm">
            <div class="flex items-center justify-between gap-3">
              <dt class="text-muted-foreground">{{ t('inbox.recipients') }}</dt>
              <dd class="text-right font-medium">{{ t('inbox.audienceLabel') }}</dd>
            </div>
            <div class="flex items-center justify-between gap-3">
              <dt class="text-muted-foreground">{{ t('inbox.destination') }}</dt>
              <dd class="text-right font-medium">{{ t('inbox.title') }} / {{ t('inbox.system') }}</dd>
            </div>
          </dl>
        </section>
        <section>
          <h2 class="border-b border-border pb-2 text-lg font-medium">{{ t('inbox.livePreview') }}</h2>
          <div class="mt-3 flex gap-3 rounded-md border bg-surface p-4">
            <div
              class="flex size-9 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground"
            >
              <Megaphone class="size-4" />
            </div>
            <div class="min-w-0 flex-1 space-y-2 text-sm [overflow-wrap:anywhere]">
              <h3 class="font-semibold">{{ title.trim() || t('inbox.noticeName') }}</h3>
              <p
                class="scrollbar-none max-h-48 overflow-y-auto overscroll-y-contain whitespace-pre-wrap leading-6"
                :class="{ 'text-muted-foreground': !content.trim() }"
              >
                {{ content.trim() || t('inbox.previewHint') }}
              </p>
            </div>
          </div>
        </section>
      </aside>
    </div>
    <Dialog :open="preview" @update:open="toggle">
      <DialogContent class="scrollbar-none max-h-[90dvh] overflow-y-auto overscroll-y-contain">
        <DialogHeader>
          <DialogTitle>{{ t('inbox.preview') }}</DialogTitle>
          <DialogDescription>{{ t('inbox.audience') }}</DialogDescription>
        </DialogHeader>
        <div class="space-y-3 rounded-md border p-4 text-sm [overflow-wrap:anywhere]">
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
