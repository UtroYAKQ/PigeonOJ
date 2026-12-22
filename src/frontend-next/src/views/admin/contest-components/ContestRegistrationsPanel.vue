<script setup lang="ts">
import { computed, h, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { adminListContestRegistrations, type AdminContestRegistration } from '@/api/admin'
import { listTeamContestRegistrations } from '@/api/teams'
import OverflowText from '@/components/common/OverflowText.vue'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { usePagination } from '@/composables/usePagination'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{ contestId: string; teamId?: string | null; showIdentifier?: boolean }>()
const { t } = useI18n()
const draft = ref('')
const keyword = ref('')
const rows = ref<AdminContestRegistration[]>([])
const loading = ref(false)
const failure = ref('')
const { page, pageSize, total, resetPage, changePage, changeSize, beginLoad, isCurrent } =
  usePagination()

async function load(): Promise<void> {
  const seq = beginLoad()
  const requestedPage = page.value
  loading.value = true
  failure.value = ''
  try {
    const query = {
      page: requestedPage,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
    }
    const result = props.teamId
      ? await listTeamContestRegistrations(props.teamId, props.contestId, query)
      : await adminListContestRegistrations(props.contestId, query)
    if (!isCurrent(seq)) return
    total.value = result.total
    const lastPage = Math.max(1, Math.ceil(total.value / pageSize.value))
    if (requestedPage > lastPage) {
      changePage(lastPage)
      await load()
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

function search(): void {
  keyword.value = Array.from(draft.value.trim()).slice(0, 64).join('')
  resetPage()
  void load()
}

function onPage(value: number): void {
  if (value === page.value) return
  changePage(value)
  void load()
}

function onSize(value: number): void {
  if (value === pageSize.value) return
  changeSize(value)
  void load()
}

watch(() => props.contestId, () => {
  draft.value = ''
  rows.value = []
  total.value = 0
  search()
}, { immediate: true })

const columns = computed<AppTableColumn<AdminContestRegistration>[]>(() => [
  {
    key: 'index',
    title: '#',
    width: '48px',
    align: 'center',
    cellClass: 'tabular-nums text-muted-foreground',
    cell: (_, index) => (page.value - 1) * pageSize.value + index + 1,
  },
  {
    key: 'nickname',
    title: t('teams.members.user'),
    cell: (row) => h('div', { class: 'flex min-w-0 items-center gap-2' }, [
      h(BaseAvatar, { src: row.avatar_url, kind: 'user', size: 28 }),
      h(UserProfileLink, { userId: row.user_id, nickname: row.nickname }),
    ]),
  },
  ...(props.showIdentifier ? [{
    key: 'participant_identifier',
    title: t('contests.identifier.label'),
    cell: (row: AdminContestRegistration) => h(OverflowText, { text: row.participant_identifier || '—' }),
  }] : []),
  {
    key: 'registered_at',
    title: t('contests.tools.registeredAt'),
    width: '146px',
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
    cell: (row) => formatDateTime(row.registered_at),
  },
])
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2.5">
    <SearchFilterBar
      v-model:keyword="draft"
      :placeholder="t(showIdentifier ? 'contests.identifier.search' : 'teams.members.search')"
      inline
      @search="search"
      @reset="search"
    >
      <template #actions>
        <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
      </template>
    </SearchFilterBar>
    <ErrorState v-if="failure" :message="failure" class="py-8" @retry="load" />
    <PaginatedTable
      v-else
      :columns="columns"
      :data="rows"
      :row-key="(row) => row.user_id"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[20, 50, 100]"
      :empty-text="t('contests.tools.noRegistrations')"
      :min-width="showIdentifier ? '520px' : '320px'"
      show-size-picker
      @update:page="onPage"
      @update:page-size="onSize"
    >
      <template #pager-left>{{ t('contests.list.registeredCount', { count: total }) }}</template>
    </PaginatedTable>
  </div>
</template>
