<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Plus } from '@lucide/vue'
import { homeworkApi, type Homework } from '@/api/homework'
import { listTeamProblemSets } from '@/api/teams'
import type { ProblemSetSummary } from '@/types'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { formatDateTime } from '@/utils/format'
import { confirmDialog, message } from '@/utils/feedback'

const props = defineProps<{ teamId: string; isAdmin: boolean }>()
const router = useRouter()
const { t } = useI18n()
const api = homeworkApi(props.teamId)
const page = ref(1)
const total = ref(0)
const rows = ref<Homework[]>([])
const loading = ref(false)
const creating = ref(false)
const saving = ref(false)
const sets = ref<ProblemSetSummary[]>([])
const form = reactive({
  title: '', set_id: '', instructions: '', starts_at: '', due_at: '', allow_late: false, show_editorial: false,
})
const columns = computed<AppTableColumn<Homework>[]>(() => [
  { key: 'title', title: t('teams.hw.name'), cell: row => row.title },
  { key: 'starts_at', title: t('teams.hw.start'), cell: row => formatDateTime(row.starts_at) },
  { key: 'due_at', title: t('teams.hw.due'), cell: row => formatDateTime(row.due_at) },
  { key: 'status', title: t('problems.detail.status'), cell: row => {
    if (Date.now() < Date.parse(row.starts_at)) return t('teams.hw.wait')
    if (Date.now() < Date.parse(row.due_at)) return t('teams.hw.open')
    return t(row.allow_late ? 'teams.hw.allow' : 'teams.hw.closed')
  } },
])

function fail(error: unknown) {
  message.error(error instanceof Error ? error.message : t('common.operationFailed'))
}
let sequence = 0
async function load(next = 1) {
  const seq = ++sequence
  loading.value = true
  try {
    const data = await api.list(next)
    if (seq !== sequence) return
    rows.value = data.items
    total.value = data.total
    page.value = next
  } catch (error) { fail(error) }
  finally { if (seq === sequence) loading.value = false }
}

async function prepare() {
  try {
    const options: ProblemSetSummary[] = []
    for (let n = 1; ; n++) {
      const result = await listTeamProblemSets(props.teamId, { page: n, page_size: 100, status: 'active' })
      options.push(...result.items)
      if (!result.items.length || options.length >= result.total) break
    }
    sets.value = options
    creating.value = true
  } catch (error) { fail(error) }
}
function open(row: Homework) {
  void router.push(`/teams/${props.teamId}/homeworks/${row.id}`)
}
async function publish() {
  if (!form.set_id || !form.title.trim() || saving.value) return
  if (Date.parse(form.due_at) <= Math.max(Date.now(), Date.parse(form.starts_at) || 0)) {
    message.warning(t('teams.hw.badDate'))
    return
  }
  if (!await confirmDialog({ title: t('teams.hw.create'), content: t('teams.hw.confirm'),
    positiveText: t('teams.hw.create'), negativeText: t('action.cancel') })) return
  saving.value = true
  try {
    open(await api.create({ ...form, starts_at: form.starts_at ? new Date(form.starts_at).toISOString() : null,
      due_at: new Date(form.due_at).toISOString() }))
  } catch (error) { fail(error) }
  finally { saving.value = false }
}
onMounted(() => load())
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto">
    <div class="flex items-center justify-end gap-2">
      <Button v-if="isAdmin && !creating" size="toolbar" @click="prepare">
        <Plus class="size-4" />{{ t('teams.hw.create') }}
      </Button>
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load(page)" />
    </div>
    <form v-if="creating && isAdmin" class="grid shrink-0 gap-4 rounded-lg border bg-card p-4 text-sm md:grid-cols-2" @submit.prevent="publish">
      <label class="grid gap-2">{{ t('teams.hw.name') }}
        <Input v-model="form.title" required maxlength="128" />
      </label>
      <div class="grid gap-2">
        {{ t('teams.hw.source') }}
        <Select v-model="form.set_id">
          <SelectTrigger class="w-full" :aria-label="t('teams.hw.source')">
            <SelectValue :placeholder="t(sets.length ? 'teams.hw.pick' : 'teams.hw.noSets')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="item in sets" :key="item.id" :value="item.id">{{ item.title }}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <label class="grid gap-2">{{ t('teams.hw.startHint') }}
        <Input v-model="form.starts_at" type="datetime-local" />
      </label>
      <label class="grid gap-2">{{ t('teams.hw.due') }}
        <Input v-model="form.due_at" type="datetime-local" required />
      </label>
      <label class="grid gap-2 md:col-span-2">{{ t('teams.hw.instructions') }}
        <textarea v-model="form.instructions" class="rounded-md border bg-background p-2" maxlength="4000" />
      </label>
      <label class="flex items-center gap-2"><input v-model="form.allow_late" type="checkbox" />{{ t('teams.hw.allow') }}</label>
      <label class="flex items-center gap-2"><input v-model="form.show_editorial" type="checkbox" />{{ t('teams.hw.editorial') }}</label>
      <div class="flex justify-end gap-2 md:col-span-2">
        <Button type="button" variant="outline" @click="creating = false">{{ t('action.cancel') }}</Button>
        <Button type="submit" :disabled="saving || !form.set_id || !form.title.trim()">{{ t('teams.hw.create') }}</Button>
      </div>
    </form>
    <PaginatedTable v-if="!creating" :columns="columns" :data="rows" :loading="loading" :total="total"
      :page="page" :page-size="20" :row-click="open" :empty-text="t('teams.hw.empty')" @update:page="load" />
  </div>
</template>
