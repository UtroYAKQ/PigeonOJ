<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { languageRatios, type LanguageRatio } from '@/api/admin'
import { languageOptions } from '@/constants/languages'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { message } from '@/utils/feedback'

const { t } = useI18n()
const emit = defineEmits<{ saved: [] }>()
const rows = ref<LanguageRatio[]>([])
const open = ref(false)
const loading = ref(false)
const saving = ref(false)
const baseline = ref<LanguageRatio[]>([])
const factors = ['time_ratio', 'memory_ratio'] as const

const changedRows = computed(() => {
  const originals = new Map(baseline.value.map(row => [row.language, row]))
  return rows.value.filter(row => {
    const original = originals.get(row.language)
    return !original || factors.some(key => row[key] !== original[key])
  })
})
const dirty = computed(() => changedRows.value.length > 0)

function acceptRows(result: LanguageRatio[]): void {
  rows.value = result
  baseline.value = result.map(row => ({ ...row }))
}

let loadSeq = 0

async function load(): Promise<void> {
  const seq = ++loadSeq
  rows.value = []
  baseline.value = []
  loading.value = true
  try {
    const result = await languageRatios()
    if (seq !== loadSeq) return
    acceptRows(result)
  } catch (err) {
    if (seq === loadSeq) message.error(err instanceof Error ? err.message : t('config.loadFailed'))
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function setOpen(next: boolean): void {
  if (saving.value || next === open.value) return
  open.value = next
  if (next) void load()
  else {
    ++loadSeq
    rows.value = []
    baseline.value = []
    loading.value = false
  }
}

async function save(): Promise<void> {
  if (saving.value || loading.value || !rows.value.length || !dirty.value) return
  const changes = changedRows.value
  if (changes.some(row => factors.some(key => !(row[key] > 0 && row[key] <= 100)))) {
    message.error(t('config.invalidRatio'))
    return
  }
  saving.value = true
  try {
    // Send only edited languages so another administrator's unrelated changes survive.
    acceptRows(await languageRatios(changes))
    message.success(t('config.ratiosSaved'))
    open.value = false
    emit('saved')
  } catch (err) {
    message.error(err instanceof Error ? err.message : t('config.saveFailed'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="setOpen">
    <DialogTrigger as-child>
      <Button variant="outline" size="sm">{{ t('action.edit') }}</Button>
    </DialogTrigger>

    <DialogContent class="max-h-[86vh] overflow-y-auto sm:max-w-[580px]" :show-close-button="!saving">
      <DialogHeader>
        <DialogTitle class="pr-8 text-lg font-medium">{{ t('config.ratios') }}</DialogTitle>
        <DialogDescription class="sr-only">{{ t('config.ratios') }}</DialogDescription>
      </DialogHeader>
      <form class="min-w-0 space-y-4" @submit.prevent="save">
        <Table class="table-fixed">
          <colgroup>
            <col />
            <col class="w-[30%] sm:w-[128px]" />
            <col class="w-[30%] sm:w-[128px]" />
          </colgroup>
          <TableHeader>
            <TableRow class="hover:bg-transparent">
              <TableHead class="pl-0 whitespace-normal">{{ t('config.ratioLanguage') }}</TableHead>
              <TableHead class="whitespace-normal">{{ t('config.timeRatio') }}</TableHead>
              <TableHead class="pr-0 whitespace-normal">{{ t('config.memoryRatio') }}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow class="hover:bg-transparent">
              <TableCell class="pl-0 whitespace-normal text-muted-foreground">{{ t('config.baseline') }}</TableCell>
              <TableCell class="tabular-nums">1 ×</TableCell>
              <TableCell class="pr-0 tabular-nums">1 ×</TableCell>
            </TableRow>
            <template v-if="loading">
              <TableRow v-for="index in 5" :key="index" class="hover:bg-transparent">
                <TableCell class="pl-0"><Skeleton class="h-4 w-16 max-w-full" /></TableCell>
                <TableCell><Skeleton class="h-9 w-full" /></TableCell>
                <TableCell class="pr-0"><Skeleton class="h-9 w-full" /></TableCell>
              </TableRow>
            </template>
            <TableRow v-else-if="!rows.length" class="hover:bg-transparent">
              <TableCell :colspan="3" class="text-center text-muted-foreground">{{ t('common.noData') }}</TableCell>
            </TableRow>
            <template v-else>
              <TableRow v-for="row in rows" :key="row.language" class="hover:bg-transparent">
                <TableCell class="pl-0 whitespace-normal">
                  {{ languageOptions.find(opt => opt.value === row.language)?.label ?? row.language }}
                </TableCell>
                <TableCell v-for="key in factors" :key="key" :class="key === 'memory_ratio' ? 'pr-0' : ''">
                  <Input
                    v-model.number="row[key]"
                    type="number" step="any" min="0" max="100" required :disabled="saving"
                    class="h-9 w-full tabular-nums"
                    :aria-label="row.language + ' ' + t(key === 'time_ratio' ? 'config.timeRatio' : 'config.memoryRatio')"
                  />
                </TableCell>
              </TableRow>
            </template>
          </TableBody>
        </Table>
        <DialogFooter>
          <Button variant="outline" size="sm" type="button" :disabled="saving" @click="setOpen(false)">
            {{ t('action.cancel') }}
          </Button>
          <Button type="submit" size="sm" :disabled="loading || saving || !rows.length || !dirty" :aria-busy="saving">
            <PageActionLabel :loading="saving">{{ t('action.save') }}</PageActionLabel>
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
