<script setup lang="ts">
import { computed, h } from 'vue'
import { useI18n } from 'vue-i18n'

import { homeworkScore, type HomeworkDetail, type Progress } from '@/api/homework'
import ColumnLineList from '@/components/common/ColumnLineList.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import type { AppTableColumn } from '@/components/common/table-types'

const props = defineProps<{ task: HomeworkDetail }>()

const { t } = useI18n()

const columns = computed<AppTableColumn<Progress>[]>(() => [
  {
    key: 'member',
    title: t('teams.hw.member'),
    width: '200px',
    cell: (row) => h(UserProfileLink, { userId: row.user_id, nickname: row.nickname }),
    cellClass: 'font-medium',
  },
  {
    key: 'progress',
    title: t('teams.hw.progress'),
    width: '96px',
    align: 'center',
    cell: (row) => `${row.solved.length}/${props.task.problems.length}`,
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'score',
    title: t('teams.hw.score'),
    width: '90px',
    align: 'right',
    headerClass: 'border-r border-border',
    cell: (row) => String(homeworkScore(row)),
    cellClass: 'tabular-nums font-semibold border-r border-border',
  },
  ...props.task.problems.map((problem, index): AppTableColumn<Progress> => ({
    key: `problem-${problem.id}`,
    title: `#${index + 1}`,
    width: '64px',
    align: 'center',
    cell: (row) => {
      const score = row.scores[problem.id]
      if (score == null) return h('span', { class: 'text-muted-foreground' }, '—')
      return h(
        'span',
        { class: row.solved.includes(problem.id) ? 'font-medium' : 'text-muted-foreground' },
        String(score),
      )
    },
    cellClass: 'tabular-nums',
  })),
])
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <ColumnLineList
      :columns="columns"
      :items="task.members"
      :empty-text="t('teams.hw.rosterEmpty')"
    />
  </div>
</template>
