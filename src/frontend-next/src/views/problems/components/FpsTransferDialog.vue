<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { FileArchive, Loader2, Upload } from '@lucide/vue'

import {
  exportProblemPackage,
  exportProblemXml,
  exportProblemsZip,
  importProblems,
} from '@/api/problems'
import InlineNotice from '@/components/common/InlineNotice.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { TagType } from '@/constants/dict'
import { message } from '@/utils/feedback'
import type {
  KattisPackageVersion,
  ProblemImportFormat,
  ProblemImportResult,
  ProblemImportVisibility,
  ProblemPackageFormat,
} from '@/types'

const props = defineProps<{
  open: boolean
  /** 列表勾选的题目 id（批量导出；跨页保留） */
  selectedIds: string[]
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  /** 导入成功且确有新题写入后通知宿主刷新列表 */
  imported: []
}>()

const { t } = useI18n()

const tab = ref<'import' | 'export'>('import')
const importing = ref(false)
const exporting = ref(false)
const importFile = ref<File | null>(null)
const importResult = ref<ProblemImportResult | null>(null)
const importInput = ref<HTMLInputElement>()
const importFormat = ref<ProblemImportFormat>('auto')
const importVisibility = ref<ProblemImportVisibility>('public')
const exportFormat = ref<ProblemPackageFormat>('fps')
const exportVersion = ref<KattisPackageVersion>('2025-09')

const STATUS_TONES: Record<string, TagType> = {
  published: 'success',
  failed: 'danger',
  draft: 'warning',
  draft_spj: 'warning',
  duplicate: 'info',
  skipped_spj: 'info',
  unsupported: 'warning',
}

const summaryTone = computed(() =>
  importResult.value && importResult.value.imported > 0 ? 'success' : 'warning',
)

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

watch(
  () => props.open,
  (open) => {
    if (!open) return
    tab.value = 'import'
    importFile.value = null
    importResult.value = null
    importFormat.value = 'auto'
    importVisibility.value = 'public'
  },
)

function chooseImportFile(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!/\.(zip|xml|fps|kpp)$/i.test(file.name)) {
    message.error(t('problems.importFps.invalidType'))
    return
  }
  importFile.value = file
  importResult.value = null
}

async function doImport(): Promise<void> {
  if (!importFile.value || importing.value) return
  importing.value = true
  try {
    const result = await importProblems(importFile.value, importFormat.value, importVisibility.value)
    importResult.value = result
    if (result.imported > 0) emit('imported')
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('problems.importFps.failed'))
  } finally {
    importing.value = false
  }
}

/** 批量导出 ZIP；fps 单题可导出 fps.xml；polygon / icpc 要求单题 */
async function doExport(kind: 'zip' | 'xml' | 'package'): Promise<void> {
  if (exporting.value || !props.selectedIds.length) return
  if (kind === 'xml' && (props.selectedIds.length !== 1 || exportFormat.value !== 'fps')) return
  if (kind === 'package' && (props.selectedIds.length !== 1 || exportFormat.value === 'fps')) return
  exporting.value = true
  try {
    if (kind === 'xml') {
      await exportProblemXml(props.selectedIds[0]!)
    } else if (kind === 'package') {
      await exportProblemPackage(
        props.selectedIds[0]!,
        exportFormat.value,
        exportVersion.value,
      )
    } else {
      await exportProblemsZip(props.selectedIds, exportFormat.value, exportVersion.value)
    }
    message.success(t('problems.importFps.exportSuccess'))
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('problems.importFps.failed'))
  } finally {
    exporting.value = false
  }
}
</script>

<template>
  <Dialog :open="props.open" @update:open="emit('update:open', $event)">
    <DialogContent class="max-h-[85vh] w-full gap-4 overflow-y-auto">
      <DialogHeader>
        <DialogTitle class="text-[15px] font-semibold">
          {{ t('problems.importFps.title') }}
        </DialogTitle>
        <DialogDescription class="sr-only">
          {{ t('problems.importFps.title') }}
        </DialogDescription>
      </DialogHeader>

      <Tabs v-model="tab" class="gap-3">
        <TabsList>
          <TabsTrigger value="import" class="px-3 text-[12px]">
            {{ t('problems.importFps.tabImport') }}
          </TabsTrigger>
          <TabsTrigger value="export" class="px-3 text-[12px]">
            {{ t('problems.importFps.tabExport') }}
          </TabsTrigger>
        </TabsList>

        <TabsContent value="import" class="mt-0 grid gap-3">
          <p class="text-[12px] leading-6 text-muted-foreground">
            {{ t('problems.importFps.hint') }}
          </p>

          <div class="flex flex-wrap items-center gap-2.5">
            <Label for="problem-import-visibility" class="text-[13px]">
              {{ t('problems.create.visibility') }}
            </Label>
            <Select v-model="importVisibility" :disabled="importing">
              <SelectTrigger id="problem-import-visibility" class="h-9 w-[160px] text-[13px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="public">{{ t('problems.visibility.public') }}</SelectItem>
                <SelectItem value="private">{{ t('problems.visibility.private') }}</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div class="flex flex-wrap items-center gap-2.5">
            <Select v-model="importFormat">
              <SelectTrigger class="h-9 w-[160px] text-[13px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="auto">{{ t('problems.importFps.formatAuto') }}</SelectItem>
                <SelectItem value="fps">{{ t('problems.importFps.formatFps') }}</SelectItem>
                <SelectItem value="loj">{{ t('problems.importFps.formatLoj') }}</SelectItem>
                <SelectItem value="polygon">
                  {{ t('problems.importFps.formatPolygon') }}
                </SelectItem>
                <SelectItem value="icpc">{{ t('problems.importFps.formatIcpc') }}</SelectItem>
              </SelectContent>
            </Select>

            <input
              ref="importInput"
              type="file"
              accept=".zip,.xml,.fps,.kpp"
              class="hidden"
              @change="chooseImportFile"
            />
            <Button
              variant="outline"
              size="sm"
              class="shrink-0 whitespace-nowrap"
              @click="importInput?.click()"
            >
              <Upload class="size-4" />
              {{ t('problems.importFps.choose') }}
            </Button>
            <Button
              size="sm"
              class="ml-auto shrink-0 whitespace-nowrap"
              :disabled="!importFile || importing"
              @click="doImport"
            >
              <Loader2 v-if="importing" class="size-4 animate-spin" />
              {{ t('problems.importFps.start') }}
            </Button>
          </div>

          <div
            v-if="importFile"
            class="flex min-w-0 items-center gap-2 rounded-md border border-border bg-muted/30 px-2.5 py-1.5 text-[12.5px]"
          >
            <FileArchive class="size-4 shrink-0 text-muted-foreground" />
            <OverflowText class="min-w-0 flex-1 truncate" :text="importFile.name" />
            <span class="shrink-0 tabular-nums text-[11.5px] text-muted-foreground">
              {{ formatFileSize(importFile.size) }}
            </span>
          </div>

          <template v-if="importResult">
            <InlineNotice :tone="summaryTone">
              <p>
                {{
                  t('problems.importFps.summary', {
                    parsed: importResult.total_parsed,
                    imported: importResult.imported,
                  })
                }}
              </p>
              <p v-if="importResult.format">
                {{ t('problems.importFps.detectedFormat', { format: importResult.format }) }}
              </p>
              <p v-if="importResult.truncated">{{ t('problems.importFps.truncated') }}</p>
            </InlineNotice>

            <div
              v-if="importResult.results.length"
              class="grid max-h-[260px] gap-2 overflow-auto rounded-lg border border-border bg-muted/40 p-2.5"
            >
              <div
                v-for="(item, index) in importResult.results"
                :key="`${item.title}-${index}`"
                class="flex items-center gap-2 text-[12.5px]"
              >
                <ToneBadge
                  :tone="STATUS_TONES[item.status] ?? 'info'"
                  :label="t(`problems.importFps.status_${item.status}`)"
                />
                <OverflowText class="min-w-0 flex-1 truncate" :text="item.title" />
                <OverflowText
                  v-if="item.message"
                  class="max-w-[45%] truncate text-[12px] text-muted-foreground" :text="item.message" />
              </div>
            </div>
          </template>
        </TabsContent>

        <TabsContent value="export" class="mt-0 grid gap-3">
          <p class="text-[12px] leading-6 text-muted-foreground">
            {{ t('problems.importFps.exportHint') }}
          </p>

          <div class="flex flex-wrap items-center gap-2">
            <Select v-model="exportFormat">
              <SelectTrigger class="h-9 w-[148px] text-[13px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="fps">{{ t('problems.importFps.formatFps') }}</SelectItem>
                <SelectItem value="loj">{{ t('problems.importFps.formatLoj') }}</SelectItem>
                <SelectItem value="polygon">
                  {{ t('problems.importFps.formatPolygon') }}
                </SelectItem>
                <SelectItem value="icpc">{{ t('problems.importFps.formatIcpc') }}</SelectItem>
              </SelectContent>
            </Select>
            <Select v-if="exportFormat === 'icpc'" v-model="exportVersion">
              <SelectTrigger class="h-9 w-[135px] text-[13px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="2025-09">
                  {{ t('problems.importFps.version2025') }}
                </SelectItem>
                <SelectItem value="legacy-icpc">
                  {{ t('problems.importFps.versionLegacy') }}
                </SelectItem>
              </SelectContent>
            </Select>
            <div v-if="props.selectedIds.length" class="ml-auto flex items-center gap-2">
              <Button
                v-if="exportFormat === 'fps'"
                variant="outline"
                size="sm"
                :disabled="props.selectedIds.length !== 1 || exporting"
                @click="doExport('xml')"
              >
                {{ t('problems.importFps.exportXml') }}
              </Button>
              <Button
                v-if="exportFormat === 'fps'"
                size="sm"
                class="shrink-0 whitespace-nowrap"
                :disabled="exporting"
                @click="doExport('zip')"
              >
                <Loader2 v-if="exporting" class="size-4 animate-spin" />
                {{ t('problems.importFps.exportZip') }}
              </Button>
              <Button
                v-else
                size="sm"
                class="shrink-0 whitespace-nowrap"
                :disabled="props.selectedIds.length !== 1 || exporting"
                @click="doExport('package')"
              >
                <Loader2 v-if="exporting" class="size-4 animate-spin" />
                {{ t('problems.importFps.exportPackage') }}
              </Button>
            </div>
          </div>

          <div
            v-if="!props.selectedIds.length"
            class="rounded-lg border border-border bg-muted/40 px-3 py-2 text-[12.5px] text-muted-foreground"
          >
            {{ t('problems.importFps.exportNone') }}
          </div>

          <p v-else class="text-[12.5px] text-muted-foreground">
            {{ t('problems.importFps.selectedCount', { count: props.selectedIds.length }) }}
          </p>
        </TabsContent>
      </Tabs>
    </DialogContent>
  </Dialog>
</template>
