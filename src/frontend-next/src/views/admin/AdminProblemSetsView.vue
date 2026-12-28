<script setup lang="ts">
/**
 * 题单管理（管理后台，admin/tutor）：全量题单列表（含私有 / 已下线）+ 新建；
 * 行整行点击进入题单详情（编辑信息 / 编排题目 / 下线均收敛在详情页）。
 */
import { computed, h, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Archive, Plus } from '@lucide/vue'

import { adminListProblemSets } from '@/api/admin'
import { archiveOrgProblemSet } from '@/api/orgProblemSets'
import { archiveProblemSet } from '@/api/problemSets'
import { archiveTeamProblemSet } from '@/api/teams'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import IconActionButton from '@/components/common/IconActionButton.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import ProblemSetVisibilityBadge from '@/components/problemsets/ProblemSetVisibilityBadge.vue'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useListQuery } from '@/composables/useListQuery'
import { useAdminDeletion } from '@/composables/useAdminDeletion'
import { usePagination } from '@/composables/usePagination'
import { confirmAsyncDialog, message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { PageResult, ProblemSetSummary } from '@/types'

const router = useRouter()
const { t } = useI18n()

const loading = ref(false)
const sets = ref<ProblemSetSummary[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

const keyword = ref('')
const statusFilter = ref<'active' | 'archived' | null>(null)
/** 来源筛选：solo=全站题单 / team=团队题单 / org=组织题单（空 = 全部来源） */
const ownershipFilter = ref<'solo' | 'team' | 'org' | null>(null)

const deleteButton = useAdminDeletion('problem-sets', sets, load)

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result: PageResult<ProblemSetSummary> = await adminListProblemSets({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
      status: statusFilter.value ?? undefined,
      ownership: ownershipFilter.value ?? undefined,
    })
    if (!isCurrent(seq)) return
    sets.value = result.items
    total.value = result.total
  } catch (error) {
    if (!isCurrent(seq)) return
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
    { key: 'status', ref: statusFilter, type: 'string', defaultValue: null },
    { key: 'ownership', ref: ownershipFilter, type: 'string', defaultValue: null },
  ],
  { onChange: () => void load() },
)

function onSearch(): void {
  resetPage()
  sync()
  void load()
}

function onPageChange(value: number): void {
  changePage(value)
  sync()
  void load()
}

function onPageSizeChange(value: number): void {
  changeSize(value)
  sync()
  void load()
}

onMounted(load)

const statusValue = computed(() => statusFilter.value ?? 'all')
const ownershipValue = computed(() => ownershipFilter.value ?? 'all')

function updateStatus(value: string): void {
  statusFilter.value = value === 'all' ? null : (value as 'active' | 'archived')
  onSearch()
}

function updateOwnership(value: string): void {
  ownershipFilter.value = value === 'all' ? null : (value as 'solo' | 'team' | 'org')
  onSearch()
}

const columns = computed<AppTableColumn<ProblemSetSummary>[]>(() => [
  {
    key: 'title',
    minWidth: 240,
    title: t('problemSets.list.titleLabel'),
    cell: (row) =>
      h('div', { class: 'flex flex-wrap items-center gap-2 py-0.5' }, [
        h('span', { class: 'font-medium text-[13.5px]' }, row.title),
        row.team_id
          ? h(ToneBadge, { tone: 'primary', label: t('problemSets.list.ownershipTeam') })
          : row.org_id
            ? h(ToneBadge, { tone: 'info', label: t('problemSets.list.ownershipOrg') })
            : null,
        row.source_org_name
          ? h(ToneBadge, {
              tone: 'info',
              label: t('problemSets.detail.sourceOrg', { name: row.source_org_name }),
            })
          : null,
      ]),
  },
  {
    key: 'item_count',
    minWidth: 112,
    maxWidth: 210,
    title: t('problemSets.list.problemCountLabel'),
    align: 'center',
    cell: (row) => String(row.item_count),
    cellClass: 'whitespace-nowrap tabular-nums text-muted-foreground',
  },
  {
    key: 'visibility',
    title: t('problemSets.list.visibility'),
    minWidth: 104,
    maxWidth: 185,
    cell: (row) => h(ProblemSetVisibilityBadge, { visibility: row.visibility }),
  },
  {
    key: 'status',
    title: t('problemSets.list.status'),
    minWidth: 98,
    maxWidth: 166,
    cell: (row) =>
      h(ToneBadge, {
        tone: row.status === 'active' ? 'info' : 'warning',
        label: t(
          row.status === 'active' ? 'problemSets.list.active' : 'problemSets.detail.archived',
        ),
      }),
  },
  {
    key: 'created_at',
    minWidth: 148,
    maxWidth: 230,
    title: t('problemSets.list.createdAt'),
    cell: (row) => formatDateTime(row.created_at),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'actions',
    title: '',
    width: '84px',
    align: 'right',
    cell: (row) =>
      h('div', { class: 'flex items-center justify-end gap-1' }, [
        row.status === 'active'
          ? h(IconActionButton, {
              icon: Archive,
              label: t('problemSets.detail.archive'),
              tone: 'danger',
              onClick: () => handleArchive(row),
            })
          : null,
        deleteButton(row),
      ]),
  },
])

/** 新建走独立页面（表单含 Markdown 介绍）；编辑入口在题单详情页 */
function openCreate(): void {
  router.push('/admin/problem-sets/new')
}

/** 全部留在后台子路由查看：组织题单带 query.org 走组织端点，不跳前台 */
function openSet(row: ProblemSetSummary): void {
  if (row.org_id) {
    router.push(`/admin/problem-sets/${row.id}?org=${row.org_id}`)
    return
  }
  router.push(`/admin/problem-sets/${row.id}`)
}

/** 行内下线：按题单来源分派归档端点（全站 / 团队 / 组织），成功后就地刷新 */
function handleArchive(row: ProblemSetSummary): void {
  confirmAsyncDialog({
    title: t('problemSets.detail.archive'),
    content: t('problemSets.detail.archiveConfirm'),
    positiveText: t('problemSets.detail.archive'),
    danger: true,
    action: () =>
      row.team_id
        ? archiveTeamProblemSet(row.team_id, row.id)
        : row.org_id
          ? archiveOrgProblemSet(row.org_id, row.id)
          : archiveProblemSet(row.id),
    successMessage: t('common.success'),
    onAfterSuccess: () => void load(),
  })
}
</script>

<template>
  <WorkbenchShell :title="t('nav.problemSetsManage')">
    <template #toolbar>
      <SearchFilterBar
        :keyword="keyword"
        :placeholder="t('problemSets.list.search')"
        search-width="260px"
        @update:keyword="keyword = $event"
        @search="onSearch"
        @reset="onSearch"
      >
        <Select
          :model-value="statusValue"
          @update:model-value="(value) => updateStatus(String(value))"
        >
          <SelectTrigger
            class="h-9 w-[130px] text-[13px]"
            :aria-label="t('problemSets.list.status')"
          >
            <SelectValue :placeholder="t('common.allStatus')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('common.allStatus') }}</SelectItem>
            <SelectItem value="active">{{ t('problemSets.list.active') }}</SelectItem>
            <SelectItem value="archived">{{ t('problemSets.detail.archived') }}</SelectItem>
          </SelectContent>
        </Select>

        <Select
          :model-value="ownershipValue"
          @update:model-value="(value) => updateOwnership(String(value))"
        >
          <SelectTrigger
            class="h-9 w-[130px] text-[13px]"
            :aria-label="t('problemSets.list.ownership')"
          >
            <SelectValue :placeholder="t('problemSets.list.ownershipAll')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('problemSets.list.ownershipAll') }}</SelectItem>
            <SelectItem value="solo">{{ t('problemSets.list.ownershipSolo') }}</SelectItem>
            <SelectItem value="team">{{ t('problemSets.list.ownershipTeam') }}</SelectItem>
            <SelectItem value="org">{{ t('problemSets.list.ownershipOrg') }}</SelectItem>
          </SelectContent>
        </Select>

        <template #actions>
          <Button size="toolbar" @click="openCreate">
            <Plus class="size-3.5" />
            {{ t('problemSets.list.create') }}
          </Button>
        </template>
      </SearchFilterBar>
    </template>

    <PaginatedTable
      :columns="columns"
      :data="sets"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[20, 50, 100]"
      show-size-picker
      :empty-text="t('problemSets.list.empty')"
      :row-click="openSet"
      @update:page="onPageChange"
      @update:page-size="onPageSizeChange"
    >
      <template #pager-left>
        <span class="tabular-nums">{{ t('problemSets.list.totalCount', { count: total }) }}</span>
      </template>
    </PaginatedTable>
  </WorkbenchShell>
</template>
