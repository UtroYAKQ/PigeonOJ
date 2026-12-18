<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Check, Loader2, Search } from '@lucide/vue'

import { importOrgProblemSet } from '@/api/teams'
import { listOrgProblemSets } from '@/api/orgProblemSets'
import EmptyState from '@/components/common/EmptyState.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { message } from '@/utils/feedback'
import type { ProblemSetSummary } from '@/types'

const props = defineProps<{
  open: boolean
  teamId: string
  orgId: string
  orgName: string
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  imported: [setId: string]
}>()

const { t } = useI18n()

const sets = ref<ProblemSetSummary[]>([])
const loading = ref(false)
const submitting = ref(false)
const keyword = ref('')
const selectedId = ref<string | null>(null)
const page = ref(1)
const pageSize = 8
const total = ref(0)

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const canPrev = computed(() => page.value > 1 && !loading.value)
const canNext = computed(() => page.value < totalPages.value && !loading.value)

async function load(): Promise<void> {
  loading.value = true
  try {
    const result = await listOrgProblemSets(props.orgId, {
      page: page.value,
      page_size: pageSize,
      keyword: keyword.value.trim() || undefined,
    })
    sets.value = result.items
    total.value = result.total
  } catch (error) {
    sets.value = []
    total.value = 0
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    loading.value = false
  }
}

watch(
  () => props.open,
  (open) => {
    if (!open) return
    selectedId.value = null
    keyword.value = ''
    page.value = 1
    void load()
  },
)

function onSearch(): void {
  page.value = 1
  selectedId.value = null
  void load()
}

function prevPage(): void {
  if (!canPrev.value) return
  page.value -= 1
  void load()
}

function nextPage(): void {
  if (!canNext.value) return
  page.value += 1
  void load()
}

function close(): void {
  if (submitting.value) return
  emit('update:open', false)
}

function onOpenChange(value: boolean): void {
  if (submitting.value) return
  emit('update:open', value)
}

async function confirm(): Promise<void> {
  if (!selectedId.value || submitting.value) return
  submitting.value = true
  try {
    const created = await importOrgProblemSet(props.teamId, {
      org_id: props.orgId,
      set_id: selectedId.value,
    })
    message.success(t('teams.space.importOrgSetSuccess'))
    emit('imported', created.id)
    emit('update:open', false)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="onOpenChange">
    <DialogContent class="sm:max-w-[560px]">
      <DialogHeader>
        <DialogTitle>{{ t('teams.space.importOrgSet') }}</DialogTitle>
        <DialogDescription>
          {{ t('teams.space.importOrgSetDesc', { name: orgName }) }}
        </DialogDescription>
      </DialogHeader>

      <div class="flex items-center gap-2">
        <Input
          v-model="keyword"
          :placeholder="t('problemSets.list.search')"
          class="h-9"
          @keyup.enter="onSearch"
        />
        <Button variant="outline" size="sm" :disabled="loading" @click="onSearch">
          <Search class="size-3.5" />
          {{ t('action.search') }}
        </Button>
      </div>

      <div v-if="loading" class="grid min-h-[200px] place-items-center">
        <Loader2 class="size-5 animate-spin text-muted-foreground" />
      </div>

      <div v-else-if="!sets.length" class="grid min-h-[200px] place-items-center">
        <EmptyState :text="t('teams.space.importOrgSetEmpty')" />
      </div>

      <div v-else class="space-y-1.5">
        <button
          v-for="row in sets"
          :key="row.id"
          type="button"
          class="flex w-full items-center justify-between gap-3 rounded-md border px-3 py-2.5 text-left transition-colors"
          :class="
            selectedId === row.id
              ? 'border-primary bg-accent'
              : 'border-border hover:bg-accent/60'
          "
          @click="selectedId = row.id"
        >
          <OverflowText class="min-w-0 truncate text-sm font-medium" :text="row.title" />
          <span class="flex shrink-0 items-center gap-2 text-[12px] text-muted-foreground">
            <span class="tabular-nums">
              {{ t('teams.space.itemCount', { count: row.item_count }) }}
            </span>
            <Check v-if="selectedId === row.id" class="size-4 text-primary" />
          </span>
        </button>
      </div>

      <div
        v-if="!loading && total > pageSize"
        class="flex items-center justify-between gap-2 text-[12px] text-muted-foreground"
      >
        <span class="tabular-nums">
          {{ t('teams.pane.setTotal', { count: total }) }} · {{ page }}/{{ totalPages }}
        </span>
        <div class="flex items-center gap-2">
          <Button variant="outline" size="sm" :disabled="!canPrev" @click="prevPage">
            {{ t('action.prevPage') }}
          </Button>
          <Button variant="outline" size="sm" :disabled="!canNext" @click="nextPage">
            {{ t('action.nextPage') }}
          </Button>
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" size="sm" :disabled="submitting" @click="close">
          {{ t('action.cancel') }}
        </Button>
        <Button size="sm" :disabled="!selectedId || submitting" @click="confirm">
          <Loader2 v-if="submitting" class="size-3.5 animate-spin" />
          {{ t('teams.space.importOrgSetConfirm') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>