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
import { failure } from './poll'

const emit = defineEmits<{ published: [] }>()
const { t } = useI18n()
const open = ref(false),
  preview = ref(false),
  busy = ref(false)
const title = ref(''),
  content = ref('')
function compose() {
  preview.value = false
  open.value = true
}
function toggle(value: boolean) {
  if (!busy.value) open.value = value
}
async function publish() {
  if (busy.value || !preview.value) return
  busy.value = true
  try {
    await inbox.publish(title.value.trim(), content.value.trim())
    open.value = false
    title.value = ''
    content.value = ''
    message.success(t('inbox.published'))
    emit('published')
  } catch (e) {
    failure(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <Button size="sm" @click="compose">{{ t('inbox.publish') }}</Button>
  <Dialog :open="open" @update:open="toggle">
    <DialogContent class="max-h-[90dvh] overflow-auto">
      <DialogHeader>
        <DialogTitle>{{ t(preview ? 'inbox.confirmPublish' : 'inbox.publish') }}</DialogTitle>
        <DialogDescription>{{ t('inbox.audience') }}</DialogDescription>
      </DialogHeader>
      <div v-if="preview" class="space-y-3 rounded-lg border p-4 text-sm [overflow-wrap:anywhere]">
        <h3 class="font-semibold">{{ title.trim() }}</h3>
        <p class="whitespace-pre-wrap">{{ content.trim() }}</p>
      </div>
      <template v-else>
        <Input
          v-model="title"
          maxlength="120"
          :placeholder="t('inbox.subject')"
          :aria-label="t('inbox.subject')"
        />
        <Textarea
          v-model="content"
          maxlength="4000"
          rows="7"
          :placeholder="t('inbox.body')"
          :aria-label="t('inbox.body')"
        />
      </template>
      <DialogFooter>
        <Button v-if="preview" variant="outline" :disabled="busy" @click="preview = false">{{
          t('inbox.edit')
        }}</Button>
        <Button v-else variant="outline" @click="open = false">{{ t('action.cancel') }}</Button>
        <Button v-if="preview" :disabled="busy" @click="publish">{{
          t('inbox.confirmPublish')
        }}</Button>
        <Button v-else :disabled="!title.trim() || !content.trim()" @click="preview = true">{{
          t('inbox.preview')
        }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
