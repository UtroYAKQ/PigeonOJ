<script setup lang="ts">
import { computed, h, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Download, Loader2 } from '@lucide/vue'

import {
  adminExportHomeworkProgress,
  adminGetHomework,
  adminGetHomeworkProgress,
  type AdminHomeworkDetail,
  type AdminHomeworkProgress,
} from '@/api/adminHomeworks'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'

const route = useRoute()
const { t, locale } = useI18n()
const homeworkId = computed(() => String(route.params.id ?? ''))
const detail = ref<AdminHomeworkDetail | null>(null)
const detailError = ref('')
const activeTab = ref('overview')
const progress = ref<AdminHomeworkProgress[]>([])
const progressLoading = ref(false)
const progressError = ref('')
const progressLoaded = ref(false)
const exporting = ref(false)
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } = usePagination()
let detailSeq = 0

async function loadDetail(): Promise<void> {
  const seq = ++detailSeq
  detailError.value = ''
  try {
    const result = await adminGetHomework(homeworkId.value)
    if (detailSeq === seq) detail.value = result
  } catch (error) {
    if (detailSeq === seq) detailError.value = error instanceof Error ? error.message : t('common.loadFailed')
  }
}

async function loadProgress(): Promise<void> {
  const seq = beginLoad()
  progressLoading.value = true
  progressError.value = ''
  try {
    const result = await adminGetHomeworkProgress(homeworkId.value, {
      page: page.value, page_size: pageSize.value,
    })
    if (!isCurrent(seq)) return
    progress.value = result.items
    total.value = result.total
    progressLoaded.value = true
  } catch (error) {
    if (!isCurrent(seq)) return
    progressError.value = error instanceof Error ? error.message : t('common.loadFailed')
  } finally {
    if (isCurrent(seq)) progressLoading.value = false
  }
}

watch(homeworkId, () => {
  if (route.name !== 'admin-homework-detail' || !homeworkId.value) return
  beginLoad()
  detail.value = null
  progress.value = []
  progressLoading.value = false
  progressLoaded.value = false
  progressError.value = ''
  resetPage()
  total.value = 0
  activeTab.value = route.query.tab === 'progress' ? 'progress' : 'overview'
  void loadDetail()
}, { immediate: true })

watch([detail, activeTab], ([current, tab]) => {
  if (current && tab === 'progress' && !progressLoaded.value && !progressLoading.value) void loadProgress()
})

function onPageChange(value: number): void {
  changePage(value)
  void loadProgress()
}

function onPageSizeChange(value: number): void {
  changeSize(value)
  void loadProgress()
}

async function exportCsv(): Promise<void> {
  if (exporting.value) return
  exporting.value = true
  try {
    await adminExportHomeworkProgress(homeworkId.value, locale.value.startsWith('zh') ? 'zh' : 'en')
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('adminHomework.exportFailed'))
  } finally {
    exporting.value = false
  }
}

const counters = computed(() => [
  { key: 'assigned', value: detail.value?.assigned_count },
  { key: 'submitted', value: detail.value?.submitted_count },
  { key: 'completed', value: detail.value?.completed_count },
  { key: 'problems', value: detail.value?.problem_count },
])

const columns = computed<AppTableColumn<AdminHomeworkProgress>[]>(() => {
  const problemCount = detail.value?.problem_count ?? 0
  return [
    { key: 'nickname', title: t('adminHomework.nickname'), cellClass: 'truncate' },
    {
      key: 'status', title: t('adminHomework.status'), width: '176px',
      cell: (row) => {
        const done = problemCount > 0 && row.solved_problems === problemCount
        return h(ToneBadge, {
          tone: done ? 'success' : row.submission_count ? 'info' : 'default',
          label: t(done ? 'adminHomework.memberDone'
            : row.submission_count ? 'adminHomework.memberInProgress' : 'adminHomework.memberNotStarted'),
        })
      },
    },
    {
      key: 'submitted_problems', title: t('adminHomework.submittedProblems'), width: '142px', align: 'right',
      cell: (row) => `${row.submitted_problems} / ${problemCount}`,
    },
    {
      key: 'solved_problems', title: t('adminHomework.solvedProblems'), width: '138px', align: 'right',
      cell: (row) => `${row.solved_problems} / ${problemCount}`,
    },
    {
      key: 'submission_count', title: t('adminHomework.submissionCount'), width: '100px', align: 'right',
    },
    {
      key: 'late', title: t('adminHomework.late'), width: '72px',
      cell: (row) => row.late ? h(ToneBadge, { tone: 'warning', label: t('adminHomework.late') }) : '—',
    },
    {
      key: 'last_submitted_at', title: t('adminHomework.lastSubmitted'), width: '175px',
      cell: (row) => formatDateTime(row.last_submitted_at),
    },
  ]
})
</script>

<template>
  <WorkbenchShell :title="detail?.title ?? t('adminHomework.detail')">
    <div v-if="!detail" class="grid min-h-[320px] flex-1 place-items-center">
      <div v-if="detailError" class="flex flex-col items-center gap-3 text-center" role="alert">
        <p class="text-[13px] text-muted-foreground">{{ detailError }}</p>
        <Button variant="outline" size="sm" @click="loadDetail">{{ t('action.refresh') }}</Button>
      </div>
      <Loader2 v-else class="size-6 animate-spin text-muted-foreground" />
    </div>

    <template v-else>
      <div class="mb-3 flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
        <span class="break-all">{{ detail.team_name }}</span>
        <ToneBadge
          :tone="detail.status === 'active' ? 'success' : detail.status === 'upcoming' ? 'info' : 'default'"
          :label="t(`adminHomework.${detail.status}`)"
        />
        <ToneBadge tone="default" :label="t('adminHomework.readOnly')" />
      </div>

      <Tabs v-model="activeTab" class="min-w-0 flex-1">
        <TabsList class="self-start">
          <TabsTrigger value="overview">{{ t('adminHomework.overview') }}</TabsTrigger>
          <TabsTrigger value="progress">{{ t('adminHomework.progress') }}</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" class="mt-2 min-w-0 space-y-4">
          <dl class="grid grid-cols-1 gap-4 rounded-lg border bg-card p-4 sm:grid-cols-3">
            <div>
              <dt class="text-xs text-muted-foreground">{{ t('adminHomework.startsAt') }}</dt>
              <dd class="mt-1 text-sm font-medium tabular-nums">{{ formatDateTime(detail.starts_at) }}</dd>
            </div>
            <div>
              <dt class="text-xs text-muted-foreground">{{ t('adminHomework.dueAt') }}</dt>
              <dd class="mt-1 text-sm font-medium tabular-nums">{{ formatDateTime(detail.due_at) }}</dd>
            </div>
            <div>
              <dt class="text-xs text-muted-foreground">{{ t('adminHomework.late') }}</dt>
              <dd class="mt-1 text-sm font-medium">
                {{ t(detail.allow_late ? 'adminHomework.allowLate' : 'adminHomework.disallowLate') }}
              </dd>
            </div>
          </dl>
          <section class="rounded-lg border bg-card p-4">
            <h2 class="mb-2 text-sm font-semibold">{{ t('adminHomework.instructions') }}</h2>
            <p class="whitespace-pre-wrap break-words text-sm text-muted-foreground">
              {{ detail.instructions || t('adminHomework.noInstructions') }}
            </p>
          </section>
        </TabsContent>

        <TabsContent value="progress" class="mt-2 flex min-w-0 flex-col gap-3">
          <dl class="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <div v-for="{ key, value } in counters" :key="key" class="rounded-lg border bg-card p-3">
              <dt class="text-xs text-muted-foreground">{{ t(`adminHomework.${key}`) }}</dt>
              <dd class="mt-1 text-xl font-semibold tabular-nums">{{ value }}</dd>
            </div>
          </dl>
          <div class="flex flex-wrap items-start justify-between gap-2">
            <p class="max-w-[70ch] text-[13px] leading-5 text-muted-foreground">{{ t('adminHomework.reportNotes') }}</p>
            <Button variant="outline" size="sm" :disabled="exporting" @click="exportCsv">
              <Loader2 v-if="exporting" class="size-4 animate-spin" />
              <Download v-else class="size-4" />
              {{ t('adminHomework.exportCsv') }}
            </Button>
          </div>
          <div v-if="progressError" class="flex items-center gap-2 text-[13px] text-destructive" role="alert">
            {{ progressError }}
            <Button variant="outline" size="sm" @click="loadProgress">{{ t('action.refresh') }}</Button>
          </div>
          <PaginatedTable
            v-else
            :columns="columns" :data="progress" :loading="progressLoading" :total="total"
            :page="page" :page-size="pageSize" :page-sizes="[10, 20, 50, 100]"
            :row-key="(row) => row.user_id" :empty-text="t('adminHomework.noMembers')"
            @update:page="onPageChange" @update:page-size="onPageSizeChange"
          />
        </TabsContent>
      </Tabs>
    </template>
  </WorkbenchShell>
</template>
