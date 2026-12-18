<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { CalendarClock, Timer } from '@lucide/vue'
import DateTimeField from '@/components/common/DateTimeField.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { duration, virtualApi } from '@/api/virtual'
import { formatDateTime } from '@/utils/format'
import { message } from '@/utils/feedback'
import type { ContestDetail } from '@/types'

const props = defineProps<{ detail: ContestDetail }>()
const { t } = useI18n()
const router = useRouter()
const api = virtualApi(props.detail.id)
const preview = ref<{ active: string | null; solved: number }>()
const busy = ref(false)
const open = ref(false)
const options = [0, 5, 10, 'custom'] as const
const choice = ref<(typeof options)[number]>(0)
const start = ref<number | null>(null)
const lengthMs = computed(
  () => Date.parse(props.detail.end_time) - Date.parse(props.detail.start_time),
)
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
const invalid = ref(false)

onMounted(async () => {
  try {
    preview.value = await api.preview()
  } catch {
    // Ineligible contests do not offer virtual participation.
    preview.value = undefined
  }
})

function choose(value: typeof choice.value) {
  choice.value = value
  invalid.value = false
  if (value === 'custom') return
  start.value = value === 0 ? null : Math.ceil(Date.now() / 60000 + value) * 60000
}

function selectTime(value: number | null) {
  choose('custom')
  start.value = value
}

function showDialog() {
  if (!preview.value || preview.value.active) return
  choose(0)
  open.value = true
}

function enter(virtual: string) {
  return router.push({ query: { virtual } })
}

async function create() {
  if (busy.value || !preview.value || preview.value.active) return
  if (choice.value !== 0 && (!start.value || start.value <= Date.now())) {
    invalid.value = true
    return
  }
  busy.value = true
  try {
    const session = await api.start(start.value ?? undefined)
    preview.value = { ...preview.value, active: session.id }
    open.value = false
    await enter(session.id)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <template v-if="preview">
    <Button v-if="preview.active" size="sm" @click="enter(preview.active)">
      <Timer class="size-4" aria-hidden="true" />{{ t('contests.virtual.resume') }}
    </Button>
    <Button v-else size="sm" @click="showDialog">
      <Timer class="size-4" />{{ t('contests.virtual.title') }}
    </Button>
  </template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-[470px]">
      <DialogHeader>
        <DialogTitle>{{ t('contests.virtual.create') }}</DialogTitle>
        <DialogDescription>{{ detail.title }}</DialogDescription>
      </DialogHeader>
      <div class="grid grid-cols-3 gap-4 rounded-md bg-muted/60 p-3 text-sm">
        <div
          v-for="(value, key) in {
            rule: detail.rule_type,
            duration: duration(lengthMs),
            count: detail.problems.length,
          }"
          :key="key"
        >
          <p class="mb-1 text-xs text-muted-foreground">{{ t(`contests.virtual.${key}`) }}</p>
          <strong class="tabular-nums">{{ value }}</strong>
        </div>
      </div>
      <div class="space-y-2">
        <div class="flex flex-wrap items-center justify-between gap-1">
          <span class="text-sm font-medium">{{ t('contests.list.startTime') }}</span>
          <span class="text-xs text-muted-foreground">{{
            t('contests.virtual.zone', { zone })
          }}</span>
        </div>
        <div class="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
          <Button
            v-for="option in options"
            :key="option"
            size="sm"
            :aria-pressed="choice === option"
            :variant="choice === option ? 'default' : 'outline'"
            @click="choose(option)"
          >
            {{
              option === 'custom'
                ? t('contests.virtual.custom')
                : option === 0
                  ? t('contests.virtual.immediate')
                  : t('contests.virtual.delay', { n: option })
            }}
          </Button>
        </div>
        <DateTimeField
          v-if="choice !== 0"
          id="virtual-start"
          :model-value="start"
          @update:model-value="selectTime"
        />
        <p v-if="invalid" role="alert" class="text-xs text-destructive">
          {{ t('contests.virtual.future') }}
        </p>
        <div v-if="start" class="flex items-center justify-between gap-3 text-[13px]">
          <span class="flex items-center gap-1.5 text-muted-foreground"
            ><CalendarClock class="size-4" />{{ t('contests.list.endTime') }}</span
          >
          <span class="font-medium tabular-nums">{{
            formatDateTime(new Date(start + lengthMs).toISOString())
          }}</span>
        </div>
      </div>
      <div class="space-y-1 text-[13px] leading-5 text-muted-foreground">
        <p v-if="preview?.solved" class="font-medium text-foreground">
          {{ t('contests.virtual.solved', { n: preview.solved }) }}
        </p>
        <p>{{ t('contests.virtual.hint') }} {{ t('contests.virtual.data') }}</p>
      </div>
      <DialogFooter>
        <Button variant="outline" :disabled="busy" @click="open = false">{{
          t('action.cancel')
        }}</Button>
        <Button :disabled="busy" @click="create">{{ t('contests.virtual.create') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
