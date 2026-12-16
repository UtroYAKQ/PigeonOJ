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
import { Megaphone, Send } from '@lucide/vue'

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
    <form class="max-w-3xl space-y-5" @submit.prevent="toggle(true)">
      <div class="flex items-start gap-3 rounded-lg bg-muted p-4 text-sm">
        <Megaphone class="mt-0.5 size-4 shrink-0" />
        {{ t('inbox.audience') }}
      </div>
      <div class="space-y-2">
        <label for="announcement-title" class="text-sm font-medium">{{
          t('inbox.titleLabel')
        }}</label>
        <Input
          id="announcement-title"
          v-model="title"
          required
          maxlength="120"
          :placeholder="t('inbox.subject')"
        />
      </div>
      <div class="space-y-2">
        <label for="announcement-body" class="text-sm font-medium">{{
          t('inbox.bodyLabel')
        }}</label>
        <Textarea
          id="announcement-body"
          v-model="content"
          required
          maxlength="4000"
          class="min-h-56"
          :placeholder="t('inbox.body')"
        />
        <p class="text-right text-xs tabular-nums text-muted-foreground">
          {{ content.length }} / 4000
        </p>
      </div>
      <div class="flex justify-end">
        <Button type="submit" :disabled="!title.trim() || !content.trim() || busy">{{
          t('inbox.preview')
        }}</Button>
      </div>
    </form>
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
            ><Send class="size-4" />{{ t('inbox.confirmPublish') }}</Button
          >
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </PageShell>
</template>
