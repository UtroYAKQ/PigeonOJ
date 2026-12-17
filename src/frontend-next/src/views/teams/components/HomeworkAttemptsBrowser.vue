<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/http'
import { homeworkApi, type HomeworkAttempt, type HomeworkProblem } from '@/api/homework'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { languageOptions } from '@/constants/languages'
import { SUBMISSION_STATUS_VALUES } from '@/constants/submissionStatus'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import HomeworkAttemptsList from './HomeworkAttemptsList.vue'

const props = withDefaults(
  defineProps<{
    teamId: string
    homeworkId: string
    userId: string
    viewAll?: boolean
    problems: HomeworkProblem[]
    active?: boolean
    refreshToken?: number
    refreshScope?: () => Promise<void>
  }>(),
  { viewAll: false, active: true, refreshToken: 0 },
)

const emit = defineEmits<{ open: [attempt: HomeworkAttempt] }>()

const { t } = useI18n()

const api = homeworkApi(props.teamId, props.homeworkId)
const attempts = ref<HomeworkAttempt[]>([])
const loading = ref(false)
const loaded = ref(false)
const { page, pageSize, total, changePage, resetPage, beginLoad, isCurrent } = usePagination()
const query = reactive({
  keyword: '',
  problemId: 'all',
  language: 'all',
  status: 'all',
})

const problemOptions = computed(() =>
  props.problems.map((problem, index) => ({
    value: problem.id,
    label: `${index + 1} · ${problem.title}`,
  })),
)

const statusOptions = computed(() =>
  SUBMISSION_STATUS_VALUES.map((value) => ({
    value,
    label: t(`problems.status.${value}`),
  })),
)

async function load(nextPage = page.value, retryDenied = true): Promise<void> {
  if (!props.viewAll && !props.userId) return
  const seq = beginLoad()
  loading.value = true
  try {
    const filters = {
      page: nextPage,
      page_size: pageSize.value,
      problem_id: query.problemId === 'all' ? undefined : query.problemId,
      language: query.language === 'all' ? undefined : query.language,
      status: query.status === 'all' ? undefined : query.status,
    }
    const result = props.viewAll
      ? await api.submissions({
          ...filters,
          keyword: query.keyword.trim() || undefined,
        })
      : await api.attempts(props.userId, filters)
    if (!isCurrent(seq)) return
    changePage(nextPage)
    attempts.value = result.items
    total.value = result.total
    loaded.value = true
  } catch (error) {
    if (!isCurrent(seq)) return
    if (retryDenied && props.refreshScope && error instanceof ApiError && error.httpStatus === 403) {
      await props.refreshScope()
      if (isCurrent(seq)) await load(nextPage, false)
      return
    }
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

async function refreshList(): Promise<void> {
  const scope = props.viewAll
  await props.refreshScope?.()
  if (scope === props.viewAll) void load(page.value, false)
}

function onSearch(): void {
  resetPage()
  void load(1)
}

function onPageChange(value: number): void {
  void load(value)
}

watch(
  [() => props.active, () => props.userId],
  ([active, userId]) => {
    if (active && (props.viewAll || userId) && !loaded.value) void load(1)
  },
  { immediate: true },
)

watch(
  () => props.refreshToken,
  () => {
    if ((props.viewAll || props.userId) && (props.active || loaded.value)) void load()
  },
)

watch(
  () => props.viewAll,
  () => {
    if (!props.viewAll && !props.userId) return
    beginLoad()
    attempts.value = []
    total.value = 0
    query.keyword = ''
    loaded.value = false
    loading.value = false
    resetPage()
    if (props.active) void load(1)
  },
)
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2.5">
    <SearchFilterBar
      :show-search="viewAll"
      :keyword="query.keyword"
      :placeholder="t('contests.submissions.search')"
      @update:keyword="query.keyword = $event"
      @search="onSearch"
      @reset="onSearch"
    >
      <Select v-model="query.problemId" @update:model-value="onSearch">
        <SelectTrigger class="h-9 w-[180px] text-[13px]">
          <SelectValue :placeholder="t('problemSets.submissions.allProblems')" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{{ t('problemSets.submissions.allProblems') }}</SelectItem>
          <SelectItem v-for="item in problemOptions" :key="item.value" :value="item.value">
            {{ item.label }}
          </SelectItem>
        </SelectContent>
      </Select>

      <Select v-model="query.language" @update:model-value="onSearch">
        <SelectTrigger class="h-9 w-[140px] text-[13px]">
          <SelectValue :placeholder="t('problemSets.submissions.allLanguages')" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{{ t('problemSets.submissions.allLanguages') }}</SelectItem>
          <SelectItem v-for="item in languageOptions" :key="item.value" :value="item.value">
            {{ item.label }}
          </SelectItem>
        </SelectContent>
      </Select>

      <Select v-model="query.status" @update:model-value="onSearch">
        <SelectTrigger class="h-9 w-[132px] text-[13px]">
          <SelectValue :placeholder="t('common.allStatus')" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{{ t('common.allStatus') }}</SelectItem>
          <SelectItem v-for="item in statusOptions" :key="item.value" :value="item.value">
            {{ item.label }}
          </SelectItem>
        </SelectContent>
      </Select>

      <template #actions>
        <RefreshButton :loading="loading" :label="t('action.refresh')" @click="refreshList" />
      </template>
    </SearchFilterBar>

    <HomeworkAttemptsList
      :attempts="attempts"
      :problems="problems"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :show-user="viewAll"
      @update:page="onPageChange"
      @open="emit('open', $event)"
    />
  </div>
</template>
