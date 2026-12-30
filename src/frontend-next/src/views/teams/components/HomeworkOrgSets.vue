<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, h, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMediaQuery } from '@vueuse/core'

import { ApiError } from '@/api/http'
import { getOrg } from '@/api/orgs'
import { listOrgProblemSets } from '@/api/orgProblemSets'
import ErrorState from '@/components/common/ErrorState.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { formatDate } from '@/utils/format'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import { usePagination } from '@/composables/usePagination'
import { useUserStore } from '@/stores/user'
import type { ProblemSetSummary } from '@/types'

const props = defineProps<{ orgId: string; orgName: string }>()
const selected = defineModel<ProblemSetSummary | null>({ required: true })
const { t } = useI18n()
const user = useUserStore()
const draft = ref('')
const keyword = ref('')
const loading = ref(false)
const access = ref<'checking' | 'allowed' | 'denied'>('checking')
const error = ref('')
const sets = ref<ProblemSetSummary[]>([])
const { page, pageSize, total, changePage, resetPage, beginLoad, isCurrent } = usePagination({
  defaultPageSize: 10,
})

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  error.value = ''
  try {
    if (access.value === 'checking') {
      const org = await getOrg(props.orgId)
      if (!isCurrent(seq)) return
      access.value = user.isAdmin || org.my_role === 'admin' ? 'allowed' : 'denied'
      if (access.value === 'denied') {
        selected.value = null
        return
      }
    }
    const result = await listOrgProblemSets(props.orgId, {
      status: 'active',
      keyword: keyword.value || undefined,
      page: page.value,
      page_size: pageSize.value,
    })
    if (!isCurrent(seq)) return
    sets.value = result.items
    total.value = result.total
  } catch (err) {
    if (!isCurrent(seq)) return
    if (err instanceof ApiError && err.code === 2003) {
      selected.value = null
      access.value = 'denied'
    } else {
      error.value = err instanceof Error ? err.message : t('common.loadFailed')
    }
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

function onPage(value: number): void {
  changePage(value)
  void load()
}

function search(): void {
  keyword.value = draft.value.trim()
  resetPage()
  void load()
}

const narrow = useMediaQuery('(max-width: 767px)')
const columns = computed<AppTableColumn<ProblemSetSummary>[]>(() => {
  const items: AppTableColumn<ProblemSetSummary>[] = [
    {
      key: 'selection',
      width: '40px',
      align: 'center',
      cell: (row) =>
        h('input', {
          type: 'radio',
          name: 'homework-set',
          checked: selected.value?.id === row.id,
          disabled: !row.item_count,
          'aria-label': row.title,
          class: 'size-3.5 cursor-pointer align-middle accent-primary disabled:cursor-not-allowed',
          onChange: () => choose(row),
        }),
    },
    {
      key: 'title',
      title: t('problemSets.list.titleLabel'),
      cell: (row) => h('span', { class: 'whitespace-normal break-words font-medium' }, row.title),
    },
    {
      key: 'item_count',
      title: t('problemSets.list.problemCountLabel'),
      width: '84px',
      align: 'center',
      cell: (row) => String(row.item_count),
      cellClass: 'whitespace-nowrap tabular-nums text-muted-foreground',
    },
  ]
  if (!narrow.value)
    items.push({
      key: 'created_at',
      title: t('problemSets.list.createdAt'),
      width: '128px',
      cell: (row) => formatDate(row.created_at),
      cellClass: 'tabular-nums text-[12.5px] text-muted-foreground',
    })
  return items
})

function choose(row: ProblemSetSummary): void {
  if (row.item_count) selected.value = row
}

function rowClass(row: ProblemSetSummary): string {
  if (!row.item_count) return 'cursor-not-allowed opacity-50'
  return selected.value?.id === row.id ? 'bg-muted/50' : ''
}

onMounted(load)
</script>

<template>
  <div class="flex min-h-0 min-w-0 flex-1 flex-col gap-3">
    <p v-if="access === 'denied'" class="text-[13px] text-muted-foreground">
      {{ t('teams.hw.orgDenied') }}
    </p>
    <template v-else>
      <SearchFilterBar
        v-model:keyword="draft"
        class="min-h-9 shrink-0"
        inline
        search-width="260px"
        :placeholder="t('problemSets.list.search')"
        @search="search"
        @reset="search"
      >
        <template #actions>
          <OverflowText
            class="min-w-0 max-w-[30%] truncate text-[12.5px] text-muted-foreground"
            :text="orgName"
            :class="{ 'max-[399px]:hidden': selected && !sets.some((row) => row.id === selected?.id) }"
          />
          <OverflowText
            v-if="selected && !sets.some((row) => row.id === selected?.id)"
            role="status"
            class="min-w-0 max-w-[30%] truncate text-[12.5px] text-muted-foreground min-[400px]:hidden"
            :text="t('teams.hw.selectedSet', { name: selected.title })"
          />
        </template>
      </SearchFilterBar>
      <ErrorState v-if="error" :message="error" @retry="load" />
      <PaginatedTable
        v-else
        :columns="columns"
        :data="sets"
        :row-key="(row) => row.id"
        :row-click="choose"
        :row-class="rowClass"
        :loading="loading"
        :empty-text="keyword ? t('common.noData') : t('teams.space.importOrgSetEmpty')"
        :total="total"
        :page="page"
        :page-size="pageSize"
        :min-width="narrow ? '280px' : '408px'"
        class="min-h-0!"
        @update:page="onPage"
      >
        <template #pager-left>
          <span class="shrink-0">{{ t('problemSets.list.totalCount', { count: total }) }}</span>
          <OverflowText
            v-if="selected && !sets.some((row) => row.id === selected?.id)"
            role="status"
            class="min-w-0 max-w-[180px] truncate"
            :text="t('teams.hw.selectedSet', { name: selected.title })"
          />
        </template>
      </PaginatedTable>
    </template>
  </div>
</template>
