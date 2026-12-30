<script setup lang="ts">
import { computed, h, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { ArrowDown, ArrowUp, Building2, ListPlus, Loader2, Plus, Trash2 } from '@lucide/vue'

import { homeworkApi, type HomeworkProblem } from '@/api/homework'
import { searchTeamArrangeableProblems } from '@/api/teams'
import DateTimeField from '@/components/common/DateTimeField.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import IconActionButton from '@/components/common/IconActionButton.vue'
import ColumnLineList from '@/components/common/ColumnLineList.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import ProblemPicker from '@/components/problemsets/ProblemPicker.vue'
import { Button } from '@/components/ui/button'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import type { PageResult, ProblemSetSummary, ProblemSummary } from '@/types'
import { confirmDialog, message } from '@/utils/feedback'
import HomeworkOrgSets from './components/HomeworkOrgSets.vue'
import { useTeamAdminGate } from './useTeamAdminGate'

const MAX_PROBLEMS = 200
const router = useRouter()
const route = useRoute()
const teamId = String(route.params.teamId)
const { t } = useI18n()
const { team, loading, allowed, forbidden, load } = useTeamAdminGate(teamId)
const source = ref<'manual' | 'org'>('manual')
const selected = ref<ProblemSetSummary | null>(null)
const chosen = ref<HomeworkProblem[]>([])
const chosenIds = computed(() => new Set(chosen.value.map((p) => p.id)))
const pickerOpen = ref(false)
const submitting = ref(false)
const form = reactive({
  title: '',
  instructions: '',
  starts_at: null as number | null,
  due_at: null as number | null,
  allow_late: false,
  show_editorial: false,
})

function back(): void {
  void router.replace(`/teams/${teamId}?tab=homework`)
}

function candidates({
  page,
  page_size,
  keyword,
  org_only,
}: {
  page: number
  page_size: number
  keyword?: string
  org_only?: boolean
}) {
  return searchTeamArrangeableProblems(teamId, { page, page_size, keyword, org_only }) as Promise<
    PageResult<ProblemSummary>
  >
}

function add({ id, title }: HomeworkProblem): void {
  if (chosenIds.value.has(id) || chosen.value.length >= MAX_PROBLEMS) return
  chosen.value.push({ id, title })
  if (chosen.value.length === MAX_PROBLEMS) pickerOpen.value = false
}

function move(index: number, delta: number): void {
  const item = chosen.value[index]
  if (!item || index + delta < 0 || index + delta >= chosen.value.length) return
  chosen.value.splice(index, 1)
  chosen.value.splice(index + delta, 0, item)
}

const columns = computed<AppTableColumn<HomeworkProblem>[]>(() => [
  {
    key: 'order',
    title: '#',
    width: '52px',
    cell: (_, index) => String(index + 1),
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'title',
    title: t('teams.hw.problems'),
    cell: (row) => h('span', { class: 'whitespace-normal break-words font-medium' }, row.title),
  },
  {
    key: 'actions',
    width: '120px',
    align: 'right',
    cell: (_, index) =>
      h('div', { class: 'flex justify-end gap-1' }, [
        h(IconActionButton, {
          icon: ArrowUp,
          label: t('teams.hw.up'),
          disabled: index === 0,
          onClick: () => move(index, -1),
        }),
        h(IconActionButton, {
          icon: ArrowDown,
          label: t('teams.hw.down'),
          disabled: index === chosen.value.length - 1,
          onClick: () => move(index, 1),
        }),
        h(IconActionButton, {
          icon: Trash2,
          tone: 'danger',
          label: t('problemSets.detail.remove'),
          onClick: () => chosen.value.splice(index, 1),
        }),
      ]),
  },
])

async function publish(): Promise<void> {
  if (!allowed.value || loading.value || submitting.value || team.value?.status !== 'active') return
  if (!form.title.trim()) return message.warning(t('teams.hw.nameRequired'))
  const problems =
    source.value === 'manual'
      ? { problem_ids: chosen.value.map((p) => p.id) }
      : selected.value && { org_set_id: selected.value.id }
  if (!problems) return message.warning(t('teams.hw.setRequired'))
  if (problems.problem_ids?.length === 0) return message.warning(t('teams.hw.chooseProblems'))
  const due = form.due_at
  if (!due || due <= Math.max(Date.now(), form.starts_at ?? 0))
    return message.warning(t('teams.hw.badDate'))
  submitting.value = true
  try {
    if (
      !(await confirmDialog({
        title: t('teams.hw.publish'),
        content: t('teams.hw.confirm', {
          title: form.title.trim(),
          count: source.value === 'manual' ? chosen.value.length : selected.value?.item_count,
        }),
        positiveText: t('teams.hw.publish'),
      }))
    )
      return
    const created = await homeworkApi(teamId).create({
      ...problems,
      title: form.title.trim(),
      instructions: form.instructions.trim(),
      starts_at: form.starts_at == null ? null : new Date(form.starts_at).toISOString(),
      due_at: new Date(due).toISOString(),
      allow_late: form.allow_late,
      show_editorial: form.show_editorial,
    })
    message.success(t('teams.hw.createSuccess'))
    await router.replace(`/teams/${teamId}/homeworks/${created.id}`)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="mx-auto flex min-h-full w-full max-w-[1360px] flex-col px-4 pb-4 pt-4 sm:px-6 lg:h-full lg:min-h-[520px] 2xl:max-w-[1680px]">
    <header class="flex shrink-0 flex-wrap items-end justify-between gap-3 border-b pb-5">
      <div class="min-w-0">
        <h1 class="text-xl font-semibold tracking-tight">{{ t('teams.hw.create') }}</h1>
        <p class="mt-1.5 text-[13px] text-muted-foreground">{{ t('teams.hw.createHint') }}</p>
      </div>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <Button variant="outline" :disabled="submitting" @click="back">
          {{ t('action.cancel') }}
        </Button>
        <Skeleton v-if="loading" aria-hidden="true" class="h-9 w-20" />
        <Button v-else-if="allowed" :disabled="submitting || team?.status !== 'active'" :aria-busy="submitting" @click="publish">
          <PageActionLabel :loading="submitting">{{ t('teams.hw.publish') }}</PageActionLabel>
        </Button>
      </div>
    </header>
    <div v-if="loading" class="list-empty" role="status">
      <Loader2 class="size-5 animate-spin" />
    </div>
    <ErrorState
      v-else-if="!allowed"
      class="py-12"
      :message="forbidden || team ? t('teams.detail.forbidden') : t('teams.detail.loadFailed')"
      @retry="load"
    >
      <template v-if="forbidden || team" #actions />
    </ErrorState>
    <template v-else>
      <div
        class="grid min-w-0 gap-6 pt-5 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,1fr)_340px] xl:grid-cols-[minmax(0,1fr)_380px] xl:gap-8"
      >
        <div class="flex min-w-0 flex-col lg:min-h-0">
          <Tabs v-model="source" class="min-h-0 gap-3 lg:flex-1">
            <TabsList class="h-9 max-w-full shrink-0">
              <TabsTrigger value="manual" class="px-3 text-[13px]"
                ><ListPlus />{{ t('teams.hw.manual') }}</TabsTrigger
              >
              <TabsTrigger value="org" class="px-3 text-[13px]"
                ><Building2 />{{ t('teams.hw.orgSet') }}</TabsTrigger
              >
            </TabsList>
            <TabsContent value="manual" class="flex h-[420px] min-h-0 flex-col gap-3 lg:h-auto">
              <div class="flex min-h-9 shrink-0 flex-wrap items-center justify-end gap-2">
                <Button
                  variant="outline"
                  size="toolbar"
                  :disabled="chosen.length >= MAX_PROBLEMS"
                  @click="pickerOpen = true"
                >
                  <Plus class="size-4" />{{ t('problemSets.form.pickAdd') }}
                </Button>
              </div>
              <div class="flex min-h-0 flex-1 flex-col">
                <ColumnLineList
                  :items="chosen"
                  :columns="columns"
                  :row-key="(row) => row.id"
                  :empty-text="t('teams.hw.chooseProblems')"
                  min-width="280px"
                  class="min-h-0!"
                />
                <div class="shrink-0 border-t border-border pt-3">
                  <div class="flex h-9 items-center text-xs tabular-nums text-muted-foreground">
                    {{ t('teams.pane.problemTotal', { count: chosen.length }) }}
                  </div>
                </div>
              </div>
            </TabsContent>
            <TabsContent value="org" class="flex h-[420px] min-h-0 flex-col gap-3 lg:h-auto">
              <HomeworkOrgSets
                v-if="team?.org_id"
                v-model="selected"
                :org-id="team.org_id"
                :org-name="team.org_name ?? ''"
              />
              <p v-else class="text-[13px] text-muted-foreground">{{ t('teams.hw.noOrg') }}</p>
            </TabsContent>
          </Tabs>
        </div>
        <aside
          class="min-w-0 space-y-4 border-t pt-5 lg:min-h-0 lg:overflow-y-auto lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0 xl:pl-8"
        >
          <div class="grid gap-2">
            <Label for="hw-name"
              >{{ t('teams.hw.name') }} <span class="text-destructive">*</span></Label
            >
            <Input
              id="hw-name"
              v-model="form.title"
              required
              maxlength="128"
              :placeholder="t('teams.hw.namePlaceholder')"
            />
          </div>
          <div class="grid gap-2">
            <Label for="hw-instructions">{{ t('teams.hw.instructions') }}</Label>
            <Textarea
              id="hw-instructions"
              v-model="form.instructions"
              maxlength="4000"
              class="min-h-20 text-[13px]"
              :placeholder="t('teams.hw.instructionsPlaceholder')"
            />
          </div>
          <div class="border-t" role="separator" />
          <div class="grid gap-2">
            <Label for="hw-start" class="text-[13px]">{{ t('teams.hw.start') }}</Label>
            <DateTimeField id="hw-start" v-model="form.starts_at" />
            <p class="text-xs text-muted-foreground">{{ t('teams.hw.startOptional') }}</p>
          </div>
          <div class="grid gap-2">
            <Label for="hw-due" class="text-[13px]"
              >{{ t('teams.hw.due') }} <span class="text-destructive">*</span></Label
            >
            <DateTimeField id="hw-due" v-model="form.due_at" />
          </div>
          <div class="border-t" role="separator" />
          <div class="flex items-start justify-between gap-4">
            <div>
              <Label for="hw-late" class="text-[13px]">{{ t('teams.hw.allow') }}</Label>
              <p class="mt-1.5 text-xs leading-5 text-muted-foreground">
                {{ t('teams.hw.allowLateHint') }}
              </p>
            </div>
            <Switch id="hw-late" v-model="form.allow_late" />
          </div>
          <div class="flex items-start justify-between gap-4">
            <div>
              <Label for="hw-editorial" class="text-[13px]">{{ t('teams.hw.editorial') }}</Label>
              <p class="mt-1.5 text-xs leading-5 text-muted-foreground">
                {{ t('teams.hw.editorialHint') }}
              </p>
            </div>
            <Switch id="hw-editorial" v-model="form.show_editorial" />
          </div>
        </aside>
      </div>
      <ProblemPicker
        v-model:show="pickerOpen"
        :chosen-ids="chosenIds"
        :loader="candidates"
        :organization-filter="!!team?.org_id"
        @add="add"
      />
    </template>
  </div>
</template>
