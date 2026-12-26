<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { adminCleanupResource, adminListResources, adminPreviewResource } from '@/api/resources'
import type {
  ResourceItem,
  ResourceKind,
  ResourceStatus,
  ResourceSummary,
  ResourcePreview,
} from '@/api/resources'
import { Button } from '@/components/ui/button'
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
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

const { t, te } = useI18n()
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
const scanComplete = ref(false)
const metadataComplete = ref(false)
const loading = ref(false)
const loadFailed = ref(false)
const selected = ref<ResourceItem>()
const referenceOnly = ref(false)
const cleaning = ref(false)
const pendingCleanup = ref<ResourceItem>()
const preview = ref<ResourcePreview>()
const previewLoading = ref(false)
const previewFailed = ref(false)
const imageFailed = ref(false)
let previewSequence = 0
let disposed = false
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

async function load() {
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
    })
    if (!isCurrent(seq)) return
    rows.value = result.items
    total.value = result.total
    summary.value = result.summary
    metadataComplete.value = result.metadata_complete
    scanComplete.value = result.scan_complete
  } catch (error) {
    if (!isCurrent(seq)) return
    metadataComplete.value = false
    scanComplete.value = false
    loadFailed.value = true
    rows.value = []
    total.value = 0
    summary.value = undefined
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

function bytes(size: number | null) {
  if (size == null) return '—'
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
      h(
        'button',
        {
          type: 'button',
          class: 'rounded-sm focus-visible:outline-ring',
          'aria-label': `${t('admin.resources.sources')}: ${shortKey(row)}`,
          onClick: () => void openResource(row, true),
        },
        [
          h(ToneBadge, {
            tone: row.cleanup_pending ? 'warning' : tones[row.status],
            label: row.cleanup_pending
              ? t('admin.resources.cleanupPending')
              : row.status !== 'unknown' && Number.isInteger(row.reference_count)
                ? t('admin.resources.count', row.reference_count)
                : t(`admin.resources.statuses.${row.status}`),
          }),
        ],
      ),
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
            !row.cleanup_pending && (publicUrl(row) || row.kind === 'private')
              ? 'editor.preview'
              : 'admin.resources.details',
          ),
      ),
  },
])
const metrics = computed(() => [
  {
    label: t('admin.resources.total'),
    value: metadataComplete.value ? summary.value?.count.toLocaleString() : undefined,
  },
  {
    label: t('admin.resources.used'),
    value: metadataComplete.value && summary.value ? bytes(summary.value.bytes) : undefined,
  },
  {
    label: t('admin.resources.referencedTotal'),
    value: scanComplete.value ? summary.value?.referenced_count.toLocaleString() : undefined,
  },
  {
    label: t('admin.resources.unreferencedTotal'),
    value: scanComplete.value ? summary.value?.unreferenced_count.toLocaleString() : undefined,
  },
])

function sourceLabel(type: string) {
  const key = `admin.resources.sourceTypes.${type}`
  return te(key) ? t(key) : t('admin.resources.kinds.other')
}
function eligible(row: ResourceItem) {
  if (!scanComplete.value || row.reference_count !== 0 || !['private', 'inbox'].includes(row.kind))
    return false
  if (row.cleanup_pending) {
    return row.status === 'unknown' && row.can_retry_cleanup === true
  }
  return row.can_cleanup === true && row.status === 'unreferenced'
}
function cleanupLabel(row: ResourceItem) {
  return t(row.cleanup_pending ? 'admin.resources.continueCleanup' : 'admin.resources.cleanup')
}

async function openResource(row: ResourceItem, onlyReferences = false) {
  const seq = ++previewSequence
  selected.value = row
  referenceOnly.value = onlyReferences
  preview.value = undefined
  previewFailed.value = false
  imageFailed.value = false
  previewLoading.value = !onlyReferences && !row.cleanup_pending && row.kind === 'private'
  if (!previewLoading.value) return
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
  pendingCleanup.value = undefined
  selected.value = undefined
  preview.value = undefined
  previewLoading.value = false
}
function beginCleanup(row: ResourceItem) {
  if (eligible(row) && !cleaning.value) pendingCleanup.value = row
}
function cancelCleanup() {
  pendingCleanup.value = undefined
}
async function confirmCleanup() {
  const row = pendingCleanup.value
  if (!row || selected.value !== row || !eligible(row) || cleaning.value) return
  const seq = previewSequence
  cleaning.value = true
  pendingCleanup.value = undefined
  try {
    const result = row.cleanup_pending
      ? await adminCleanupResource(row.object_key, true)
      : await adminCleanupResource(row.object_key)
    if (disposed) return
    if (!result.removed) throw new Error(t('common.operationFailed'))
    if (seq === previewSequence) closePreview(false)
    message.success(t('admin.resources.cleaned'))
    if (page.value > 1 && rows.value.length === 1) {
      changePage(page.value - 1)
      sync()
    }
    await load()
  } catch (error) {
    if (disposed) return
    // A reference may have appeared after opening the dialog. Reload authoritative status.
    if (seq === previewSequence) closePreview(false)
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
    await load()
  } finally {
    cleaning.value = false
  }
}
onBeforeUnmount(() => {
  pendingCleanup.value = undefined
  disposed = true
  previewSequence++
})
</script>

<template>
  <WorkbenchShell :title="t('nav.resources')">
    <template #actions>
      <RefreshButton :loading="loading" @click="load()" />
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
      </SearchFilterBar>
      <p v-if="summary && !scanComplete" class="mt-2 text-xs text-muted-foreground">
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
          <Button variant="outline" size="sm" @click="load()">{{ t('action.refresh') }}</Button>
        </div>
      </template>
    </PaginatedTable>
    <Dialog :open="!!selected" @update:open="closePreview">
      <DialogContent v-if="selected" class="max-h-[90dvh] overflow-auto sm:max-w-xl">
        <DialogTitle>{{
          t(referenceOnly ? 'admin.resources.sources' : 'admin.resources.details')
        }}</DialogTitle>
        <DialogDescription class="sr-only">{{ t('admin.resources.details') }}</DialogDescription>
        <img
          v-if="!referenceOnly && !selected.cleanup_pending && publicUrl(selected) && !imageFailed"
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
        <div
          v-if="!referenceOnly && !selected.cleanup_pending && selected.kind === 'private'"
          class="min-w-0 space-y-2"
        >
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
          <template v-if="!referenceOnly">
            <dt class="text-muted-foreground">{{ t('admin.resources.size') }}</dt>
            <dd>{{ bytes(selected.size) }}</dd>
          </template>
          <dt class="text-muted-foreground">{{ t('admin.resources.status') }}</dt>
          <dd>
            {{
              t(
                selected.cleanup_pending
                  ? 'admin.resources.cleanupPending'
                  : `admin.resources.statuses.${selected.status}`,
              )
            }}
          </dd>
          <template v-if="selected.reference_sources?.length">
            <dt class="text-muted-foreground">{{ t('admin.resources.sources') }}</dt>
            <dd>
              <ul class="space-y-1">
                <li
                  v-for="source in selected.reference_sources"
                  :key="source.source_type"
                  class="flex gap-3"
                >
                  <span>{{ sourceLabel(source.source_type) }}</span>
                  <span class="tabular-nums text-muted-foreground">{{ source.count }}</span>
                </li>
              </ul>
            </dd>
          </template>
          <template v-if="!referenceOnly">
            <dt class="text-muted-foreground">{{ t('admin.resources.modified') }}</dt>
            <dd>{{ formatDateTime(selected.last_modified) }}</dd>
          </template>
        </dl>
        <div v-if="!referenceOnly" class="flex justify-end border-t pt-3">
          <Button
            type="button"
            variant="outline"
            size="sm"
            :disabled="!eligible(selected) || cleaning"
            @click="beginCleanup(selected)"
            >{{ cleanupLabel(selected) }}</Button
          >
        </div>
        <AlertDialog v-if="pendingCleanup" :open="true" @update:open="$event || cancelCleanup()">
          <AlertDialogContent size="sm">
            <AlertDialogHeader>
              <AlertDialogTitle>{{ cleanupLabel(pendingCleanup) }}</AlertDialogTitle>
              <AlertDialogDescription>{{
                t(
                  pendingCleanup.cleanup_pending
                    ? 'admin.resources.confirmContinueCleanup'
                    : 'admin.resources.confirmCleanup',
                  { id: shortKey(pendingCleanup) },
                )
              }}</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <Button variant="outline" @click="cancelCleanup">{{ t('action.cancel') }}</Button>
              <Button variant="destructive" @click="confirmCleanup">{{
                cleanupLabel(pendingCleanup)
              }}</Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </DialogContent>
    </Dialog>
  </WorkbenchShell>
</template>
