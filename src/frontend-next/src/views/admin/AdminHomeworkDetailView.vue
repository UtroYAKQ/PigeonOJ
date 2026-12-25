<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useTimestamp } from '@vueuse/core'
import { Loader2, Settings2 } from '@lucide/vue'

import { adminGetHomework, adminHomeworkMembers, type AdminHomeworkDetail } from '@/api/admin'
import ColumnLineList from '@/components/common/ColumnLineList.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import HomeworkStatusBadge from '@/components/teams/HomeworkStatusBadge.vue'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { formatDateTime } from '@/utils/format'
import HomeworkRosterPanel from '@/views/teams/components/HomeworkRosterPanel.vue'
import AdminHomeworkSettingsDialog from './AdminHomeworkSettingsDialog.vue'

type Problem = AdminHomeworkDetail['problems'][number]
const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const now = useTimestamp({ interval: 30000 })
const task = ref<AdminHomeworkDetail | null>(null)
useNavigationCrumbTitle(() => task.value?.title)
const editing = ref(false)
const loading = ref(false)
const failure = ref('')
const tab = computed(() => (route.query.tab === 'roster' ? 'roster' : 'problems'))
let request = 0

async function load(): Promise<void> {
  const seq = ++request
  loading.value = true
  failure.value = ''
  try {
    const data = await adminGetHomework(String(route.params.homeworkId))
    if (seq === request) task.value = data
  } catch (error) {
    if (seq !== request) return
    task.value = null
    failure.value = error instanceof Error ? error.message : t('common.loadFailed')
  } finally {
    if (seq === request) loading.value = false
  }
}
watch(
  () => route.params.homeworkId,
  (id) => {
    if (!id) return
    editing.value = false
    task.value = null
    void load()
  },
  { immediate: true },
)

function changeTab(value: string | number): void {
  void router.replace({ query: { ...route.query, tab: value === 'roster' ? 'roster' : undefined } })
}

function preview(row: Problem): void {
  void router.push({
    name: 'admin-homework-problem-preview',
    params: { homeworkId: route.params.homeworkId, problemId: row.id },
    query: { org: row.org_id || undefined },
  })
}

const columns = computed<AppTableColumn<Problem>[]>(() => [
  {
    key: 'index',
    title: '#',
    width: '68px',
    cellClass: 'tabular-nums text-muted-foreground',
    cell: (_, index) => index + 1,
  },
  {
    key: 'title',
    title: t('teams.hw.problems'),
    cellClass: 'font-medium',
  },
  {
    key: 'view',
    align: 'right',
    width: '108px',
    cell: () => t('action.view'),
    cellClass: 'text-xs text-muted-foreground',
  },
])
</script>

<template>
  <WorkbenchShell :title="task?.title || t('admin.homeworks.detail')">
    <template v-if="task" #actions>
      <Button
        v-if="task.team_status === 'active'"
        size="toolbar"
        variant="outline"
        @click="editing = true"
      >
        <Settings2 class="size-3.5" />{{ t('admin.homeworks.settings') }}
      </Button>
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
    </template>
    <template v-if="task">
      <div
        class="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px] text-muted-foreground"
      >
        <HomeworkStatusBadge :starts-at="task.starts_at" :due-at="task.due_at" :now="now" />
        <span
          >{{ [task.org_name, task.team_name].filter(Boolean).join(' / ') }}
          <template v-if="task.team_status === 'disbanded'">
            · {{ t('admin.teams.statusDisbanded') }}</template
          >
        </span>
        <span>{{ t('admin.homeworks.creator') }} · {{ task.creator_nickname }}</span>
        <span class="tabular-nums"
          >{{ formatDateTime(task.starts_at) }} – {{ formatDateTime(task.due_at) }}</span
        >
        <span>{{ t(task.allow_late ? 'teams.hw.allow' : 'teams.hw.noLate') }}</span>
      </div>
      <Tabs :model-value="tab" class="flex min-h-0 flex-1 flex-col" @update:model-value="changeTab">
        <TabsList class="self-start">
          <TabsTrigger value="problems">{{ t('teams.hw.problems') }}</TabsTrigger>
          <TabsTrigger value="roster">{{ t('teams.hw.roster') }}</TabsTrigger>
        </TabsList>
        <TabsContent value="problems" class="mt-2.5 flex min-h-0 flex-1 flex-col gap-3">
          <p
            v-if="task.instructions"
            class="max-h-32 overflow-auto whitespace-pre-wrap break-words text-[13px] leading-6 text-muted-foreground"
          >
            {{ task.instructions }}
          </p>
          <ColumnLineList
            :columns="columns"
            :items="task.problems"
            :row-click="preview"
            :row-key="(row) => row.id"
          />
        </TabsContent>
        <TabsContent value="roster" class="mt-2.5 flex min-h-0 flex-1 flex-col">
          <HomeworkRosterPanel
            :task="task"
            :team-id="task.team_id"
            :active="tab === 'roster'"
            :load-members="adminHomeworkMembers.bind(null, task.id)"
          />
        </TabsContent>
      </Tabs>
      <AdminHomeworkSettingsDialog
        v-if="editing"
        :row="task"
        @close="editing = false"
        @saved="load"
      />
    </template>
    <ErrorState v-else-if="failure" :message="failure" @retry="load" />
    <div v-else class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>
  </WorkbenchShell>
</template>
