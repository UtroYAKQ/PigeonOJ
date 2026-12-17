<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'

import { adminGetTeam, adminListTeams } from '@/api/admin'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import type { TeamAdminSummary } from '@/types'

const props = defineProps<{ modelValue: string }>()
const emit = defineEmits<{ 'update:modelValue': [id: string] }>()
const { t } = useI18n()
const open = ref(false)
const selectedName = ref('')
const keyword = ref('')
const teams = ref<TeamAdminSummary[]>([])
const page = ref(0)
const total = ref(0)
const loading = ref(false)
const error = ref(false)
let seq = 0

const label = computed(() => selectedName.value || props.modelValue || t('adminHomework.allTeams'))

watch(() => props.modelValue, async (id, _previous, onCleanup) => {
  selectedName.value = ''
  if (!id) return
  const known = teams.value.find((team) => team.id === id)
  if (known) {
    selectedName.value = known.name
    return
  }
  let stale = false
  onCleanup(() => { stale = true })
  try {
    const team = await adminGetTeam(id)
    if (!stale) selectedName.value = team.name
  } catch {
    // The ID still identifies the applied filter; allow clearing it even if the name cannot load.
  }
}, { immediate: true })

async function load(next = 1): Promise<void> {
  const request = ++seq
  error.value = false
  loading.value = true
  if (next === 1) {
    teams.value = []
    page.value = 0
    total.value = 0
  }
  try {
    const result = await adminListTeams({ page: next, page_size: 20, keyword: keyword.value.trim() })
    if (request !== seq) return
    teams.value = next === 1 ? result.items : [...teams.value, ...result.items]
    page.value = next
    total.value = result.total
  } catch {
    if (request === seq) error.value = true
  } finally {
    if (request === seq) loading.value = false
  }
}

function select(id: string): void {
  emit('update:modelValue', id)
  open.value = false
}

watch(open, (isOpen) => {
  if (isOpen) void load()
})

watch(keyword, (_value, _previous, onCleanup) => {
  if (!open.value) return
  ++seq
  teams.value = []
  page.value = 0
  total.value = 0
  loading.value = true
  const timer = setTimeout(() => { void load() }, 200)
  onCleanup(() => clearTimeout(timer))
})
</script>

<template>
  <Popover v-model:open="open">
    <PopoverTrigger as-child>
      <Button variant="outline" class="h-9 max-w-[220px] justify-between gap-2 text-[13px] font-normal">
        <span class="truncate">{{ label }}</span>
        <ChevronDown class="size-4 shrink-0 text-muted-foreground" />
      </Button>
    </PopoverTrigger>
    <PopoverContent align="start" class="w-64 space-y-2 p-2">
      <Input
        v-model="keyword"
        class="h-8 text-[13px]"
        :aria-label="t('adminHomework.findTeam')"
        :placeholder="t('adminHomework.findTeam')"
      />
      <div class="max-h-64 space-y-0.5 overflow-y-auto">
        <Button
          variant="ghost" size="sm" class="w-full justify-start"
          :aria-pressed="!modelValue"
          @click="select('')"
        >{{ t('adminHomework.allTeams') }}</Button>
        <Button
          v-for="team in teams" :key="team.id"
          variant="ghost" size="sm" class="w-full justify-start"
          :aria-pressed="modelValue === team.id"
          @click="select(team.id)"
        ><span class="truncate">{{ team.name }}</span></Button>
        <p v-if="error" class="px-2 py-1 text-xs text-destructive">
          {{ t('adminHomework.teamLoadFailed') }}
          <button class="ml-1 underline" @click="load(page + 1)">{{ t('action.refresh') }}</button>
        </p>
        <p v-else-if="!loading && teams.length === 0" class="px-2 py-1 text-xs text-muted-foreground">
          {{ t('adminHomework.noTeams') }}
        </p>
        <Button
          v-if="!error && teams.length < total" variant="ghost" size="sm" class="w-full"
          :disabled="loading" @click="load(page + 1)"
        >{{ t('adminHomework.moreTeams') }}</Button>
      </div>
    </PopoverContent>
  </Popover>
</template>
