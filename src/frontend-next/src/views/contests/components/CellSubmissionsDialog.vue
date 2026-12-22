<script setup lang="ts">
import { computed, h } from 'vue'
import { useI18n } from 'vue-i18n'

import ColumnLineList from '@/components/common/ColumnLineList.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import {
  Dialog,
  DialogContent,
  DialogDescription,

  DialogTitle,
} from '@/components/ui/dialog'
import { formatDateTime } from '@/utils/format'
import type { ContestSubmissionItem } from '@/types'

const props = defineProps<{
  open: boolean
  loading: boolean
  items: ContestSubmissionItem[]
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  openSubmission: [item: ContestSubmissionItem]
}>()

const { t } = useI18n()

const columns = computed<AppTableColumn<ContestSubmissionItem>[]>(() => [
  {
    key: 'status',
    minWidth: 148,
    title: t('problems.detail.status'),
    cell: (item) => h(StatusTag, { status: item.status }),
  },
  {
    key: 'score',
    width: '64px',
    title: t('problems.submission.score'),
    align: 'right',
    cell: (item) => String(item.score ?? '-'),
    cellClass: 'tabular-nums',
  },
  {
    key: 'time_used_ms',
    width: '84px',
    title: t('problems.submission.time'),
    align: 'right',
    cell: (item) => `${item.time_used_ms ?? '-'} ms`,
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'memory_used_kb',
    width: '100px',
    title: t('problems.submission.memory'),
    align: 'right',
    cell: (item) => `${item.memory_used_kb ?? '-'} KB`,
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'language',
    width: '100px',
    title: t('problems.detail.language'),
    cell: (item) => item.language,
    cellClass: 'text-[12.5px]',
  },
  {
    key: 'created_at',
    width: '152px',
    title: t('contests.submissions.submitTime'),
    cell: (item) => formatDateTime(item.created_at),
    cellClass: 'tabular-nums text-muted-foreground',
  },
])

function onOpenChange(value: boolean): void {
  emit('update:open', value)
}
</script>

<template>
  <Dialog :open="open" @update:open="onOpenChange">
    <DialogContent
      class="flex h-[min(72vh,520px)] flex-col gap-0 overflow-hidden p-0 sm:max-w-3xl"
    >
      <div class="border-b border-border px-5 py-4 pr-12">
        <DialogTitle class="text-[15px] font-semibold">
          <slot name="title" /> · {{ t('contests.board.successfulSubmissions') }}
        </DialogTitle>
        <DialogDescription class="sr-only">
          {{ t('contests.board.successfulSubmissions') }}
        </DialogDescription>
      </div>

      <div class="min-h-0 flex-1 p-4">
        <ColumnLineList
          class="h-full"
          :columns="columns"
          :items="props.items"
          :loading="loading"
          :row-click="(item) => emit('openSubmission', item)"
          :empty-text="t('contests.board.emptyCellSubmissions')"
        />
      </div>
    </DialogContent>
  </Dialog>
</template>
