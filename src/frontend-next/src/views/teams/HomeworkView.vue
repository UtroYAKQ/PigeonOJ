<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { homeworkApi, type HomeworkDetail, type Progress } from '@/api/homework'
import { useUserStore } from '@/stores/user'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import SubmissionResult from '@/components/submission/SubmissionResult.vue'
import { Button } from '@/components/ui/button'
import type { Submission } from '@/types'
import { formatDateTime } from '@/utils/format'
import { message } from '@/utils/feedback'

const { t } = useI18n()
const route = useRoute()
const user = useUserStore()
const team = computed(() => String(route.params.teamId))
const api = computed(() => homeworkApi(team.value, String(route.params.homeworkId)))
const task = ref<HomeworkDetail>()
const loading = ref(false)
const selected = ref<Progress>()
const attempts = ref<Submission[]>([])
const submission = ref<Submission>()
const feedback = ref('')
const page = ref(1)
const total = ref(0)
const mine = computed(() => task.value?.members.find(row => row.user_id === user.user?.id))
const title = (pid?: string) => task.value?.problems.find(item => item.id === pid)?.title
const sum = (row: Progress) => Object.values(row.scores).reduce((a, b) => a + b, 0)
let version = 0
function fail(error: unknown) {
  message.error(error instanceof Error ? error.message : t('common.operationFailed'))
}
async function select(row: Progress, next = 1) {
  const seq = ++version
  if (selected.value?.user_id !== row.user_id) feedback.value = row.feedback ?? ''
  selected.value = row
  submission.value = undefined
  attempts.value = []
  total.value = 0
  try {
    const data = await api.value.attempts(row.user_id, next)
    if (seq !== version) return
    attempts.value = data.items
    page.value = next
    total.value = data.total
  } catch (error) { fail(error) }
}
async function load(keep = false) {
  const uid = keep ? selected.value?.user_id : null
  const seq = ++version
  selected.value = undefined
  task.value = undefined
  loading.value = true
  try {
    const data = await api.value.detail()
    if (seq !== version) return
    task.value = data
    const row = data.members.find(m => m.user_id === uid) ?? mine.value
    if (row) void select(row)
  } catch (error) { fail(error) }
  finally { if (task.value || seq === version) loading.value = false }
}
async function inspect(id: string) {
  const seq = ++version
  try {
    const result = await api.value.submission(id)
    if (version === seq) submission.value = result
  } catch (error) { fail(error) }
}
async function save(row: Progress) {
  const text = feedback.value
  try {
    await api.value.feedback(row.user_id, text)
    row.feedback = text
    message.success(t('teams.hw.saved'))
  } catch (error) { fail(error) }
}
watch(api, () => load(), { immediate: true })
</script>

<template>
  <WorkbenchShell :title="task?.title || t('teams.hw.title')">
    <template #actions>
      <RouterLink class="text-sm text-primary" :to="`/teams/${team}?tab=homework`">{{ t('teams.hw.back') }}</RouterLink>
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load(true)" />
    </template>
    <div v-if="task" class="space-y-5 overflow-auto pb-6 text-sm">
      <div class="flex flex-wrap gap-3 text-muted-foreground">
        <span>{{ formatDateTime(task.starts_at) }} – {{ formatDateTime(task.due_at) }}</span>
        <span>{{ t(task.allow_late ? 'teams.hw.allow' : 'teams.hw.noLate') }}</span>
        <span v-if="!task.can_submit">{{ t(task.problems.length ? 'teams.hw.disabled' : 'teams.hw.wait') }}</span>
      </div>
      <p v-if="task.instructions" class="whitespace-pre-wrap break-words">{{ task.instructions }}</p>
      <section v-if="task.problems.length" class="divide-y rounded-lg border bg-card">
        <div class="flex justify-between p-3 font-medium">
          <span>{{ t('teams.hw.problems') }}</span>
          <span v-if="mine">{{ t('teams.hw.progress') }} {{ mine.solved.length }} / {{ task.problems.length }}</span>
        </div>
        <RouterLink v-for="(problem, i) in task.problems" :key="problem.id"
          class="flex justify-between gap-3 p-3 hover:bg-muted" :to="`${route.path}/problems/${problem.id}`">
          <span>{{ i + 1 }}. {{ problem.title }}</span>
          <span class="tabular-nums">{{ mine?.solved.includes(problem.id) ? 'AC' : '' }} {{ mine?.scores[problem.id] ?? '—' }}</span>
        </RouterLink>
      </section>
      <p v-if="mine?.feedback" class="whitespace-pre-wrap rounded-lg bg-muted p-3">{{ t('teams.hw.feedback') }} · {{ mine.feedback }}</p>
      <section v-if="task.can_manage" class="space-y-2">
        <h2 class="font-semibold">{{ t('teams.hw.roster') }} · {{ task.members.length }}</h2>
        <div class="overflow-x-auto rounded-lg border">
          <table class="w-full whitespace-nowrap text-left tabular-nums">
            <thead class="bg-muted text-xs text-muted-foreground">
              <tr>
                <th class="p-3">{{ t('teams.hw.member') }}</th>
                <th class="p-3">{{ t('teams.hw.progress') }}</th>
                <th class="p-3">{{ t('teams.hw.score') }}</th>
                <th v-for="(problem, i) in task.problems" :key="problem.id" class="p-3" :title="problem.title">#{{ i + 1 }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in task.members" :key="row.user_id" class="cursor-pointer border-t hover:bg-muted"
                :class="{ 'bg-muted': selected?.user_id === row.user_id }" @click="select(row)">
                <td class="p-3"><button class="text-primary">{{ row.nickname }}</button> {{ row.late ? t('teams.hw.late') : '' }}</td>
                <td class="p-3">{{ row.solved.length }} / {{ task.problems.length }}</td>
                <td class="p-3">{{ sum(row) }}</td>
                <td v-for="problem in task.problems" :key="problem.id" class="p-3">
                  {{ row.solved.includes(problem.id) ? 'AC' : '' }} {{ row.scores[problem.id] ?? '—' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <section v-if="selected" class="space-y-3">
        <h2 class="font-semibold">{{ selected.nickname }} · {{ t('teams.hw.attempts') }}</h2>
        <div v-if="task.can_manage" class="flex items-end gap-2">
          <textarea v-model="feedback" maxlength="2000" :placeholder="t('teams.hw.feedback')" :aria-label="t('teams.hw.feedback')"
            class="min-w-0 flex-1 rounded-lg border bg-background p-2" />
          <Button @click="save(selected)">{{ t('teams.hw.save') }}</Button>
        </div>
        <p v-if="!attempts.length" class="text-muted-foreground">{{ t('teams.hw.none') }}</p>
        <button v-for="row in attempts" :key="row.id" class="flex w-full flex-wrap items-center gap-4 border-b p-2 text-left hover:bg-muted" @click="inspect(row.id)">
          <span class="flex-1">{{ title(row.problem_id) }}</span>
          <span v-if="row.is_late">{{ t('teams.hw.late') }}</span>
          <StatusTag :status="row.status" />
          <span>{{ row.score }}</span><span>{{ row.language }}</span><span>{{ formatDateTime(row.created_at!) }}</span>
        </button>
        <div v-if="total > 20" class="flex gap-3">
          <Button variant="outline" :disabled="page === 1" @click="select(selected, page - 1)">←</Button>
          {{ page }} / {{ Math.ceil(total / 20) }}
          <Button variant="outline" :disabled="page * 20 >= total" @click="select(selected, page + 1)">→</Button>
        </div>
        <SubmissionResult v-if="submission" :key="submission.id" :submission="submission" />
      </section>
    </div>
  </WorkbenchShell>
</template>
