<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { BookOpen, PenLine } from '@lucide/vue'

import { getEditorial, listSolutions } from '@/api/community'
import EmptyState from '@/components/common/EmptyState.vue'
import FilterCheckbox from '@/components/common/FilterCheckbox.vue'
import MarkdownView from '@/components/common/MarkdownView.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import SolutionShareList from '@/components/community/SolutionShareList.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import type { EditorialView, SolutionSummary } from '@/types'
import { useSolutionContext } from './useSolutionContext'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()
const isTeamContext = computed(() => Boolean(route.params.teamId))
const { problemId, solutionsBase } = useSolutionContext()
const contestId = computed(() =>
  route.params.cid ? String(route.params.cid) : undefined,
)
const activeTab = ref<'official' | 'share'>('official')

const editorial = ref<EditorialView | null>(null)
const editorialLoading = ref(false)
let editorialSequence = 0
const canWriteSolution = computed(() =>
  userStore.isLoggedIn && !isTeamContext.value && editorial.value?.can_create_solution === true,
)

const solutions = ref<SolutionSummary[]>([])
const loading = ref(false)
const keyword = ref('')
const mineOnly = ref(false)
const { page, pageSize, total, changePage, resetPage, beginLoad, isCurrent } = usePagination()

async function loadEditorial(): Promise<void> {
  if (!problemId.value) return
  const sequence = ++editorialSequence
  editorial.value = null
  editorialLoading.value = true
  try {
    const result = await getEditorial(problemId.value, contestId.value)
    if (sequence === editorialSequence) editorial.value = result
  } catch (error) {
    if (sequence === editorialSequence) {
      message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    }
  } finally {
    if (sequence === editorialSequence) editorialLoading.value = false
  }
}

async function loadSolutions(): Promise<void> {
  if (!problemId.value) return
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await listSolutions(problemId.value, {
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
      mine: mineOnly.value || undefined,
      contest_id: contestId.value,
    })
    if (!isCurrent(seq)) return
    solutions.value = result.items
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
  { onChange: () => void loadSolutions() },
)

function onSearch(): void {
  resetPage()
  sync()
  void loadSolutions()
}

function onMineChange(value: boolean): void {
  mineOnly.value = value
  onSearch()
}

function onPageChange(value: number): void {
  changePage(value)
  sync()
  void loadSolutions()
}

function openSolution(solution: SolutionSummary): void {
  void router.push(`${solutionsBase.value}/${solution.id}`)
}

function write(): void {
  if (!canWriteSolution.value) return
  void router.push(`${solutionsBase.value}/new`)
}

onMounted(() => {
  void loadEditorial()
  void loadSolutions()
})
</script>

<template>
  <WorkbenchShell :title="t('problems.solutions.title')">
    <template #actions>

      <RefreshButton
        :loading="loading || editorialLoading"
        :label="t('action.refresh')"
        @click="
          () => {
            loadEditorial()
            loadSolutions()
          }
        "
      />
    </template>

    <Tabs v-model="activeTab" class="min-h-0 flex-1 gap-2">
      <TabsList class="shrink-0">
        <TabsTrigger value="official" class="px-3 text-[12.5px]">
          {{ t('problems.solutions.officialTab') }}
        </TabsTrigger>
        <TabsTrigger value="share" class="px-3 text-[12.5px]">
          {{ t('problems.solutions.shareTab') }}
        </TabsTrigger>
      </TabsList>

      <TabsContent value="official" class="flex min-h-0 flex-col overflow-y-auto">
        <div v-if="editorialLoading" class="grid flex-1 place-items-center">
          <span class="text-[13px] text-muted-foreground">{{ t('common.loading') }}</span>
        </div>
        <Card v-else class="flex min-h-0 flex-1 flex-col px-5 py-4">
          <MarkdownView v-if="editorial?.solution" :source="editorial.solution" />
          <div v-else class="grid min-h-0 flex-1 place-items-center">
            <EmptyState
              :icon="BookOpen"
              :text="t('problems.solutions.officialEmpty')"
            />
          </div>

        </Card>
      </TabsContent>

      <TabsContent value="share" class="flex min-h-0 flex-col gap-3">
        <SearchFilterBar
          :keyword="keyword"
          :placeholder="t('problems.solutions.searchPlaceholder')"
          @update:keyword="keyword = $event"
          @search="onSearch"
          @reset="onSearch"
        >
          <template #actions>
            <FilterCheckbox
              v-if="userStore.isLoggedIn"
              id="solutions-mine"
              :model-value="mineOnly"
              :label="t('problems.solutions.mineOnly')"
              @update:model-value="onMineChange"
            />
            <Button
              v-if="canWriteSolution"
              size="toolbar"
              @click="write"
            >
              <PenLine class="size-4" />
              {{ t('problems.solutions.write') }}
            </Button>
          </template>
        </SearchFilterBar>

        <SolutionShareList
          :solutions="solutions"
          :loading="loading"
          :total="total"
          :page="page"
          :page-size="pageSize"
          :empty-text="t(mineOnly ? 'problems.solutions.mineEmpty' : 'problems.solutions.empty')"
          @open="openSolution"
          @update:page="onPageChange"
        />
      </TabsContent>
    </Tabs>
  </WorkbenchShell>
</template>