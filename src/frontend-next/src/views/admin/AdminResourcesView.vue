<script setup lang="ts">
import { computed, h, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { adminListResources, adminPreviewResource } from '@/api/resources'
import type {
  ResourceItem,
  ResourceKind,
  ResourceStatus,
  ResourceSummary,
  ResourcePreview,
} from '@/api/resources'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import type { Tone } from '@/components/common/tone'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { copyToClipboard } from '@/utils/clipboard'
import { formatDateTime } from '@/utils/format'

const { t } = useI18n()
const kinds: ResourceKind[] = ['public', 'private', 'inbox', 'thumbnail', 'other']
const statuses: ResourceStatus[] = ['referenced', 'unreferenced', 'unknown']
const tones: Record<ResourceStatus, Tone> = {
  referenced: 'success',
  unreferenced: 'default',
  unknown: 'default',
}
const keyword = ref('')
const kind = ref<ResourceKind | 'all'>('all')
const status = ref<ResourceStatus | 'all'>('all')
const rows = ref<ResourceItem[]>([])
const summary = ref<ResourceSummary>()
const scannedAt = ref('')
const scanComplete = ref(false)
const loading = ref(false)
const loadFailed = ref(false)
const selected = ref<ResourceItem>()
const preview = ref<ResourcePreview>()
const previewLoading = ref(false)
const previewFailed = ref(false)
const imageFailed = ref(false)
let previewSequence = 0
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

async function load(refresh = false) {
  const seq = beginLoad()
  loading.value = true
  loadFailed.value = false
  try {
    const result = await adminListResources({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value.trim() || undefined,
      kind: kind.value === 'all' ? undefined : kind.value,
      status: status.value === 'all' ? undefined : status.value,
      refresh,
    })
    if (!isCurrent(seq)) return
    rows.value = result.items
    total.value = result.total
    summary.value = result.summary
    scannedAt.value = result.scanned_at
    scanComplete.value = result.scan_complete
  } catch (error) {
    if (!isCurrent(seq)) return
    scanComplete.value = false
    loadFailed.value = true
    rows.value = []
    total.value = 0
    summary.value = undefined
    scannedAt.value = ''
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}
const { sync } = useListQuery(
  [
    { key: 'page', ref: page, type: 'number', defaultValue: 1 },
    { key: 'page_size', ref: pageSize, type: 'number', defaultValue: 20 },
    { key: 'keyword', ref: keyword, type: 'string', defaultValue: '' },
    {
      key: 'kind',
      ref: kind,
      defaultValue: 'all',
      parse: (value) => (kinds.includes(value as ResourceKind) ? (value as ResourceKind) : 'all'),
    },
    {
      key: 'status',
      ref: status,
      defaultValue: 'all',
      parse: (value) =>
        statuses.includes(value as ResourceStatus) ? (value as ResourceStatus) : 'all',
    },
  ],
  { onChange: () => void load() },
)
function search() {
  resetPage()
  sync()
  void load()
}
function selectKind(value: unknown) {
  kind.value = value as ResourceKind | 'all'
  search()
}
function selectStatus(value: unknown) {
  status.value = value as ResourceStatus | 'all'
  search()
}
function onPage(value: number) {
  changePage(value)
  sync()
  void load()
}
function onSize(value: number) {
  changeSize(value)
  sync()
  void load()
}
onMounted(() => void load())

function bytes(size: number) {
  if (size < 1024) return `${size} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let n = size / 1024
  let index = 0
  while (n >= 1024 && index < units.length - 1) {
    n /= 1024
    index++
  }
  return `${n.toFixed(n >= 100 ? 0 : 1)} ${units[index]}`
}
function shortKey(row: ResourceItem) {
  const match = /\/([a-f0-9]{64})(?:@w\d+\.webp)?$/.exec(row.object_key)
  return match?.[1]?.slice(0, 8) ?? row.object_key
}
async function copyKey(row: ResourceItem) {
  if (await copyToClipboard(row.object_key)) message.success(t('common.copied'))
  else message.error(t('common.copyFailed'))
}
function publicUrl(row: ResourceItem) {
  return /^blobs\/public\/[a-f0-9]{64}(?:@w(?:96|192|384|640|960|1280)\.webp)?$/.test(
    row.object_key,
  )
    ? `/api/v1/files/${row.object_key}`
    : undefined
}
const columns = computed<AppTableColumn<ResourceItem>[]>(() => [
  {
    key: 'object_key',
    title: t('admin.resources.key'),
    minWidth: 130,
    cell: (row) =>
      h(
        'button',
        {
          type: 'button',
          title: row.object_key,
          'aria-label': `${t('action.copy')}: ${row.object_key}`,
          class: 'font-mono text-xs text-left break-all focus-visible:outline-ring rounded-sm',
          onClick: () => void copyKey(row),
        },
        shortKey(row),
      ),
  },
  {
    key: 'kind',
    title: t('admin.resources.kind'),
    minWidth: 125,
    cell: (row) => t(`admin.resources.kinds.${row.kind}`),
  },
  {
    key: 'size',
    title: t('admin.resources.size'),
    width: '110px',
    cell: (row) => bytes(row.size),
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'status',
    title: t('admin.resources.status'),
    minWidth: 120,
    cell: (row) =>
      h(ToneBadge, { tone: tones[row.status], label: t(`admin.resources.statuses.${row.status}`) }),
  },
  {
    key: 'last_modified',
    title: t('admin.resources.modified'),
    minWidth: 174,
    cell: (row) => formatDateTime(row.last_modified),
    cellClass: 'text-muted-foreground tabular-nums',
  },
  {
    key: 'action',
    title: t('admin.resources.action'),
    width: '90px',
    cell: (row) =>
      h(
        Button,
        {
          size: 'sm',
          variant: 'outline',
          onClick: () => {
            void openResource(row)
          },
        },
        () =>
          t(
            publicUrl(row) || row.kind === 'private' ? 'editor.preview' : 'admin.resources.details',
          ),
      ),
  },
])
const metrics = computed(() => [
  { label: t('admin.resources.total'), value: summary.value?.count.toLocaleString() },
  { label: t('admin.resources.used'), value: summary.value && bytes(summary.value.bytes) },
  {
    label: t('admin.resources.referencedTotal'),
    value: scanComplete.value ? summary.value?.referenced_count.toLocaleString() : undefined,
  },
  {
    label: t('admin.resources.unreferencedTotal'),
    value: scanComplete.value ? summary.value?.unreferenced_count.toLocaleString() : undefined,
  },
])

async function openResource(row: ResourceItem) {
  const seq = ++previewSequence
  selected.value = row
  preview.value = undefined
  previewFailed.value = false
  imageFailed.value = false
  previewLoading.value = row.kind === 'private'
  if (row.kind !== 'private') return
  try {
    const result = await adminPreviewResource(row.object_key)
    if (seq === previewSequence) preview.value = result
  } catch {
    if (seq === previewSequence) previewFailed.value = true
  } finally {
    if (seq === previewSequence) previewLoading.value = false
  }
}
function closePreview(open: boolean) {
  if (open) return
  previewSequence++
  selected.value = undefined
  preview.value = undefined
  previewLoading.value = false
}
</script>

<template>
  <WorkbenchShell :title="t('nav.resources')">
    <template #actions>
      <RefreshButton :loading="loading" @click="load(true)" />
    </template>
    <template #toolbar>
      <div
        class="mb-3 grid grid-cols-2 divide-x divide-border overflow-hidden rounded-md border md:grid-cols-4"
      >
        <div v-for="metric in metrics" :key="metric.label" class="border-b px-4 py-3 md:border-b-0">
          <div class="text-xs text-muted-foreground">{{ metric.label }}</div>
          <div class="mt-1 text-lg font-semibold tabular-nums">{{ metric.value ?? '—' }}</div>
        </div>
      </div>
      <SearchFilterBar
        :keyword="keyword"
        :placeholder="t('admin.resources.search')"
        @update:keyword="keyword = $event"
        @search="search"
        @reset="search"
      >
        <Select :model-value="kind" @update:model-value="selectKind">
          <SelectTrigger class="h-9 w-[144px]" :aria-label="t('admin.resources.kind')"
            ><SelectValue
          /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('admin.resources.allKinds') }}</SelectItem>
            <SelectItem v-for="item in kinds" :key="item" :value="item">{{
              t(`admin.resources.kinds.${item}`)
            }}</SelectItem>
          </SelectContent>
        </Select>
        <Select :model-value="status" @update:model-value="selectStatus">
          <SelectTrigger class="h-9 w-[144px]" :aria-label="t('admin.resources.status')"
            ><SelectValue
          /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('admin.resources.allStatuses') }}</SelectItem>
            <SelectItem v-for="item in statuses" :key="item" :value="item">{{
              t(`admin.resources.statuses.${item}`)
            }}</SelectItem>
          </SelectContent>
        </Select>
        <template #actions>
          <span v-if="scannedAt" class="text-xs text-muted-foreground">{{
            t('admin.resources.scanned', { time: formatDateTime(scannedAt) })
          }}</span>
        </template>
      </SearchFilterBar>
      <p v-if="scannedAt && !scanComplete" class="mt-2 text-xs text-muted-foreground">
        {{ t('admin.resources.incomplete') }}
      </p>
    </template>
    <PaginatedTable
      :columns="columns"
      :data="rows"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[20, 50, 100]"
      show-size-picker
      :row-key="(row: ResourceItem) => row.object_key"
      :empty-text="t('admin.resources.empty')"
      @update:page="onPage"
      @update:page-size="onSize"
    >
      <template v-if="loadFailed" #empty>
        <div class="flex flex-col items-center gap-3 text-muted-foreground">
          <span>{{ t('common.loadFailed') }}</span>
          <Button variant="outline" size="sm" @click="load(true)">{{ t('action.refresh') }}</Button>
        </div>
      </template>
    </PaginatedTable>
    <Dialog :open="!!selected" @update:open="closePreview">
      <DialogContent v-if="selected" class="max-h-[90dvh] overflow-auto sm:max-w-xl">
        <DialogTitle>{{ t('admin.resources.details') }}</DialogTitle>
        <DialogDescription class="sr-only">{{ t('admin.resources.details') }}</DialogDescription>
        <img
          v-if="publicUrl(selected) && !imageFailed"
          @error="imageFailed = true"
          :src="publicUrl(selected)"
          :alt="t('editor.preview')"
          class="mx-auto max-h-[48dvh] max-w-full rounded object-contain"
        />
        <p
          v-else-if="imageFailed"
          class="rounded border px-3 py-4 text-center text-sm text-muted-foreground"
        >
          {{ t('admin.resources.unavailable') }}
        </p>
        <div v-if="selected.kind === 'private'" class="min-w-0 space-y-2">
          <Skeleton v-if="previewLoading" class="h-35 w-full" />
          <template v-else-if="preview && preview.content !== null">
            <div v-if="preview.problem_title" class="text-sm font-medium break-all">
              {{ preview.problem_title }}
            </div>
            <pre
              class="max-h-[40dvh] min-h-24 overflow-auto rounded border bg-muted/35 p-3 font-mono text-xs whitespace-pre-wrap break-all"
              >{{ preview.content }}</pre>
            <p v-if="preview.truncated" class="text-xs text-muted-foreground">
              {{ t('admin.resources.truncated') }}
            </p>
          </template>
          <p
            v-else-if="previewFailed || preview"
            class="rounded border px-3 py-4 text-center text-sm text-muted-foreground"
          >
            {{ t('admin.resources.unavailable') }}
          </p>
        </div>
        <dl class="grid grid-cols-[auto_1fr] gap-x-5 gap-y-3 text-sm">
          <dt class="text-muted-foreground">{{ t('admin.resources.key') }}</dt>
          <dd class="break-all font-mono text-xs">{{ selected.object_key }}</dd>
          <dt class="text-muted-foreground">{{ t('admin.resources.kind') }}</dt>
          <dd>{{ t(`admin.resources.kinds.${selected.kind}`) }}</dd>
          <dt class="text-muted-foreground">{{ t('admin.resources.size') }}</dt>
          <dd>{{ bytes(selected.size) }}</dd>
          <dt class="text-muted-foreground">{{ t('admin.resources.status') }}</dt>
          <dd>{{ t(`admin.resources.statuses.${selected.status}`) }}</dd>
          <dt class="text-muted-foreground">{{ t('admin.resources.modified') }}</dt>
          <dd>{{ formatDateTime(selected.last_modified) }}</dd>
        </dl>
      </DialogContent>
    </Dialog>
  </WorkbenchShell>
</template>
