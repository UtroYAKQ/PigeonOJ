<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { Share2 } from '@lucide/vue'
import { virtualLocation, type Attempt } from '@/api/virtual'
import { TooltipHint } from '@/components/ui/tooltip'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { copyToClipboard } from '@/utils/clipboard'
import { message } from '@/utils/feedback'

const props = defineProps<{ session: Attempt }>()
const { t } = useI18n()
const router = useRouter()
const open = ref(false)
const link = computed(
  () => new URL(router.resolve(virtualLocation(props.session)).href, window.location.origin).href,
)

async function copy() {
  if (await copyToClipboard(link.value)) {
    message.success(t('contests.virtual.copied'))
  } else {
    open.value = true
  }
}
</script>

<template>
  <TooltipHint :text="t('contests.virtual.share')">
    <button
      type="button"
      :aria-label="t('contests.virtual.share')"
      class="-my-1 inline-flex size-8 shrink-0 cursor-pointer items-center justify-center text-muted-foreground transition-colors hover:text-brand focus-visible:outline-2 focus-visible:outline-ring"
      @click="copy"
    >
      <Share2 class="size-4" aria-hidden="true" />
    </button>
  </TooltipHint>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ t('contests.virtual.link') }}</DialogTitle>
        <DialogDescription>{{ t('contests.virtual.copyManually') }}</DialogDescription>
      </DialogHeader>
      <Input
        :aria-label="t('contests.virtual.link')"
        :model-value="link"
        readonly
        @focus="($event.target as HTMLInputElement).select()"
      />
    </DialogContent>
  </Dialog>
</template>
