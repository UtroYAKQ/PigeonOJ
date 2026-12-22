<script setup lang="ts">
import { computed, h } from 'vue'
import { useI18n } from 'vue-i18n'
import { Clock, Info } from '@lucide/vue'

import type { HomeworkDetail, HomeworkProblem, Progress } from '@/api/homework'
import ColumnLineList from '@/components/common/ColumnLineList.vue'
import InlineNotice from '@/components/common/InlineNotice.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { renderSolveMark } from '@/utils/solveMark'

const props = defineProps<{
  task: HomeworkDetail
  mine?: Progress
  now: number
}>()

const emit = defineEmits<{ open: [problemId: string] }>()

const { t } = useI18n()

const notStarted = computed(
  () => props.task.problems.length === 0 && props.now < Date.parse(props.task.starts_at),
)

function solveState(problemId: string): boolean | undefined {
  const row = props.mine
  if (!row) return undefined
  if (row.solved.includes(problemId)) return true
  return Object.prototype.hasOwnProperty.call(row.scores, problemId) ? false : undefined
}

const columns = computed<AppTableColumn<HomeworkProblem>[]>(() => [
  {
    key: 'solved',
    title: '',
    width: '52px',
    cell: (item) => renderSolveMark(t, solveState(item.id)),
  },
  {
    key: 'order',
    width: '56px',
    title: t('problemSets.detail.orderLabel'),
    cell: (_item, index) => String(index + 1),
    cellClass: 'text-[12px] tabular-nums text-muted-foreground',
  },
  {
    key: 'title',
    minWidth: 236,
    title: t('problems.list.name'),
    cell: (item) => item.title,
    cellClass: 'font-medium',
  },
  {
    key: 'score',
    width: '68px',
    title: t('problems.submission.score'),
    align: 'right',
    cell: (item) => {
      const score = props.mine?.scores[item.id]
      return h(
        'span',
        { class: score == null ? 'text-muted-foreground' : '' },
        score == null ? '—' : String(score),
      )
    },
    cellClass: 'tabular-nums',
  },
])
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2">
    <InlineNotice v-if="notStarted" :icon="Clock">
      {{ t('teams.hw.notStartedHint') }}
    </InlineNotice>
    <template v-else>
      <InlineNotice v-if="!task.can_submit" tone="default" :icon="Info">
        {{ t('teams.hw.disabled') }}
      </InlineNotice>
      <ColumnLineList
        :columns="columns"
        :items="task.problems"
        :row-click="(item) => emit('open', item.id)"
        :empty-text="t('common.noData')"
      />
    </template>
  </div>
</template>
