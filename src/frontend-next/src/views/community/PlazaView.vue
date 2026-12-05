<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { PenLine } from '@lucide/vue'

import { listPlazaPosts } from '@/api/community'
import FilterCheckbox from '@/components/common/FilterCheckbox.vue'
import PaginatedCardGrid from '@/components/common/PaginatedCardGrid.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import PlazaPostCard from '@/components/community/PlazaPostCard.vue'
import { Button } from '@/components/ui/button'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import type { PlazaPostSummary } from '@/types'

const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const shares = ref<PlazaPostSummary[]>([])
const loading = ref(false)
const keyword = ref('')

const mineOnly = ref(false)
const { page, pageSize, total, changePage, resetPage, beginLoad, isCurrent } = usePagination()

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await listPlazaPosts({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,

      mine: mineOnly.value || undefined,
    })
    if (!isCurrent(seq)) return
    shares.value = result.items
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

    { key: 'mine_only', ref: mineOnly, type: 'boolean', defaultValue: false },
  ],
  { onChange: () => void load() },
)

function onSearch(): void {
  resetPage()
  sync()
  void load()
}

function onMineChange(value: boolean): void {
  mineOnly.value = value
  onSearch()
}

function onPageChange(value: number): void {
  changePage(value)
  sync()
  void load()
}

function openShare(share: PlazaPostSummary): void {

  void router.push(`/plaza/${share.id}`)
}

onMounted(load)
</script>

<template>
  <WorkbenchShell :title="t('nav.plaza')">
    <template #toolbar>
      <SearchFilterBar
        :keyword="keyword"
        :placeholder="t('plaza.searchPlaceholder')"
        @update:keyword="keyword = $event"
        @search="onSearch"
        @reset="onSearch"
      >
        <template #actions>
          <FilterCheckbox
            v-if="userStore.isLoggedIn"
            id="plaza-mine"
            :model-value="mineOnly"
            :label="t('plaza.mineOnly')"
            @update:model-value="onMineChange"
          />
          <Button v-if="userStore.isLoggedIn" size="toolbar" @click="router.push('/plaza/new')">
            <PenLine class="size-4" />
            {{ t('plaza.share') }}
          </Button>
          <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
        </template>
      </SearchFilterBar>
    </template>

    <PaginatedCardGrid
      :items="shares"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :empty-text="t(mineOnly ? 'plaza.mineEmpty' : 'plaza.empty')"
      @update:page="onPageChange"
    >
      <template #default="{ item }">
        <PlazaPostCard :share="item" @open="openShare" />
      </template>
    </PaginatedCardGrid>
  </WorkbenchShell>
</template>