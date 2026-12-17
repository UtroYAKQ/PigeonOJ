<script setup lang="ts">
import { computed, h, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMediaQuery } from '@vueuse/core'

import {
  homeworkApi,
  homeworkScore,
  type HomeworkDetail,
  type HomeworkStanding,
} from '@/api/homework'
import ErrorState from '@/components/common/ErrorState.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { TONE_TEXT_CLASSES } from '@/components/common/tone'
import type { AppTableColumn } from '@/components/common/table-types'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'

const props = defineProps<{
  teamId: string
  task: Pick<HomeworkDetail, 'id' | 'problems'>
  active: boolean
  loadMembers?: ReturnType<typeof homeworkApi>['members']
}>()
const { t } = useI18n()
const rows = ref<HomeworkStanding[]>([])
const loading = ref(false)
const failure = ref('')
const keyword = ref('')
const draft = ref('')
const sizes = [20, 50, 100]
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()
const { sync } = useListQuery([
  { key: 'member', ref: keyword, defaultValue: '' },
  { key: 'memberPage', ref: page, type: 'number', defaultValue: 1 },
  {
    key: 'memberSize',
    ref: pageSize,
    parse: (raw) => (sizes.includes(Number(raw)) ? Number(raw) : 20),
    defaultValue: 20,
  },
])
watch(
  keyword,
  (value) => {
    draft.value = value
  },
  { immediate: true },
)

async function load(): Promise<void> {
  const seq = beginLoad()
  if (!props.active) return
  loading.value = true
  failure.value = ''
  try {
    const getMembers = props.loadMembers ?? homeworkApi(props.teamId, props.task.id).members
    const result = await getMembers({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
    })
    if (!isCurrent(seq)) return
    total.value = result.total
    const last = Math.max(1, Math.ceil(result.total / pageSize.value))
    if (page.value > last) {
      changePage(last)
      sync('replace')
      return
    }
    rows.value = result.items
  } catch (error) {
    if (!isCurrent(seq)) return
    rows.value = []
    total.value = 0
    failure.value = error instanceof Error ? error.message : t('common.loadFailed')
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

// A refreshed detail object also refreshes the currently visible page.
watch([() => props.active, () => props.task, () => props.teamId, page, pageSize, keyword], load, {
  immediate: true,
})

function onPage(value: number): void {
  changePage(value)
  sync()
}

function onSize(value: number): void {
  changeSize(value)
  sync()
}

function search(): void {
  const next = draft.value.trim()
  if (keyword.value === next && page.value === 1) {
    void load()
    return
  }
  keyword.value = next
  resetPage()
  sync()
}

const problemCount = computed(() => props.task.problems.length)
const narrow = useMediaQuery('(max-width: 639px)')
const columns = computed<AppTableColumn<HomeworkStanding>[]>(() => [
  {
    key: 'rank',
    title: t('contests.board.rank'),
    width: narrow.value ? '52px' : '64px',
    align: 'center',
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'member',
    title: t('teams.hw.member'),
    width: narrow.value ? '124px' : '170px',
    headerClass: 'sticky left-0 z-10 bg-surface',
    cellClass: 'sticky left-0 bg-background font-medium',
    cell: (row) =>
      h('div', { class: 'flex min-w-0 items-center gap-1.5' }, [
        h(UserProfileLink, { userId: row.user_id, nickname: row.nickname }),
        row.late
          ? h('span', { class: 'shrink-0 text-[11px] text-muted-foreground' }, t('teams.hw.late'))
          : null,
      ]),
  },
  {
    key: 'solved',
    title: t('contests.board.solved'),
    width: narrow.value ? '76px' : '92px',
    align: 'center',
    cellClass: 'tabular-nums text-muted-foreground',
    cell: (row) => `${row.solved.length}/${problemCount.value}`,
  },
  {
    key: 'score',
    title: t('contests.board.totalScore'),
    width: narrow.value ? '68px' : '88px',
    align: 'right',
    cell: homeworkScore,
    cellClass: 'tabular-nums font-medium',
  },
  ...props.task.problems.map((problem, index): AppTableColumn<HomeworkStanding> => ({
    key: problem.id,
    title: `#${index + 1}`,
    headerHint: problem.title,
    width: '84px',
    align: 'center',
    cellClass: 'tabular-nums text-[12.5px]',
    cell: (row) => {
      const score = row.scores[problem.id]
      if (score == null)
        return h(
          'span',
          { class: 'text-muted-foreground/50', 'aria-label': t('teams.hw.unsubmitted') },
          '·',
        )
      if (!row.solved.includes(problem.id)) return String(score)
      return h(
        'span',
        {
          class: ['font-semibold', TONE_TEXT_CLASSES.success],
          'aria-label': `${t('teams.hw.passed')} ${score}`,
        },
        score,
      )
    },
  })),
])
</script>

<template>
  <div class="flex min-h-0 min-w-0 flex-1 flex-col gap-2.5">
    <SearchFilterBar
      v-model:keyword="draft"
      :placeholder="t('teams.members.search')"
      @search="search"
      @reset="search"
    />
    <PaginatedTable
      :columns="columns"
      :data="rows"
      :row-key="(row) => row.user_id"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="sizes"
      :min-width="narrow ? `${320 + problemCount * 84}px` : undefined"
      show-size-picker
      :empty-text="keyword ? t('common.noData') : t('teams.hw.rosterEmpty')"
      @update:page="onPage"
      @update:page-size="onSize"
    >
      <template v-if="failure" #empty>
        <ErrorState :message="failure" @retry="load" />
      </template>
      <template #pager-left>{{ t('teams.pane.memberTotal', { count: total }) }}</template>
    </PaginatedTable>
  </div>
</template>
