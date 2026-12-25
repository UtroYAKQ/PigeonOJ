<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { closeConfirm, confirmState, releaseClosedConfirm } from '@/utils/feedback'

const { t } = useI18n()
const options = computed(() => confirmState.options)

function onOpenChange(open: boolean): void {
  if (!open) closeConfirm(false)
}
</script>

<template>
  <AlertDialog :open="confirmState.open" @update:open="onOpenChange">
    <AlertDialogContent size="sm" @close-auto-focus="releaseClosedConfirm">
      <AlertDialogHeader>
        <AlertDialogTitle>{{ options?.title }}</AlertDialogTitle>
        <AlertDialogDescription v-if="options?.content" class="whitespace-pre-line">
          {{ options.content }}
        </AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter class="gap-2">
        <Button variant="outline" @click="closeConfirm(false)">
          {{ options?.negativeText ?? t('action.cancel') }}
        </Button>
        <Button :variant="options?.danger ? 'destructive' : 'default'" @click="closeConfirm(true)">
          {{ options?.positiveText ?? t('action.confirm') }}
        </Button>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>