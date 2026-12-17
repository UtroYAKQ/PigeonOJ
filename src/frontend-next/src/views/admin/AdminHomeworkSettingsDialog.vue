<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTimestamp } from '@vueuse/core'

import { adminUpdateHomework, type AdminHomeworkRow, type AdminHomeworkSettings } from '@/api/admin'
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
import { Switch } from '@/components/ui/switch'
import { message } from '@/utils/feedback'

const props = defineProps<{ row: AdminHomeworkRow }>()
const emit = defineEmits<{ saved: []; close: [] }>()
const { t } = useI18n()
const now = useTimestamp({ interval: 1000 })
const originalStart = Date.parse(props.row.starts_at)
const originalDue = Date.parse(props.row.due_at)
const locked = computed(() => originalStart <= now.value)
const start = ref<number | null>(originalStart)
const due = ref<number | null>(originalDue)
const late = ref(props.row.allow_late)
const editorial = ref(props.row.show_editorial)
const saving = ref(false)

const changes = computed(() => {
  const body: AdminHomeworkSettings = {}
  if (!locked.value && start.value != null && start.value !== originalStart)
    body.starts_at = new Date(start.value).toISOString()
  if (due.value != null && due.value !== originalDue)
    body.due_at = new Date(due.value).toISOString()
  if (late.value !== props.row.allow_late) body.allow_late = late.value
  if (editorial.value !== props.row.show_editorial) body.show_editorial = editorial.value
  return body
})

async function save(): Promise<void> {
  if (saving.value || props.row.team_status !== 'active') return
  const effectiveStart = locked.value ? originalStart : start.value
  if (effectiveStart == null || (effectiveStart !== originalStart && effectiveStart <= Date.now()))
    return message.warning(t('admin.homeworks.invalidStart'))
  if (
    due.value == null ||
    due.value <= effectiveStart ||
    (due.value !== originalDue && due.value <= Date.now())
  )
    return message.warning(t('teams.hw.badDate'))
  saving.value = true
  try {
    await adminUpdateHomework(props.row.id, changes.value)
    message.success(t('admin.homeworks.saved'))
    emit('saved')
    emit('close')
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="true" @update:open="(open) => !open && !saving && emit('close')">
    <DialogContent class="max-h-[90dvh] overflow-y-auto sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ t('admin.homeworks.settings') }}</DialogTitle>
        <DialogDescription class="break-all"
          >{{ row.team_name }} · {{ row.title }}</DialogDescription
        >
      </DialogHeader>
      <form class="space-y-4 text-[13px]" @submit.prevent="save">
        <div class="space-y-1.5">
          <label for="admin-hw-start" class="font-medium">{{ t('teams.hw.start') }}</label>
          <DateTimeField
            id="admin-hw-start"
            :model-value="locked ? originalStart : start"
            :disabled="locked || saving"
            @update:model-value="start = $event"
          />
          <p v-if="locked" class="text-xs text-muted-foreground">
            {{ t('admin.homeworks.locked') }}
          </p>
        </div>
        <div class="space-y-1.5">
          <label for="admin-hw-due" class="font-medium">{{ t('teams.hw.due') }}</label>
          <DateTimeField id="admin-hw-due" v-model="due" :disabled="saving" />
        </div>
        <div class="flex items-center justify-between gap-3 border-t pt-4">
          <label for="admin-hw-late"
            >{{ t('teams.hw.allow') }}
            <span class="mt-1 block text-xs text-muted-foreground">{{
              t('teams.hw.allowLateHint')
            }}</span>
          </label>
          <Switch id="admin-hw-late" v-model="late" :disabled="saving" />
        </div>
        <div class="flex items-center justify-between gap-3">
          <label for="admin-hw-editorial">{{ t('teams.hw.editorial') }}</label>
          <Switch id="admin-hw-editorial" v-model="editorial" :disabled="saving" />
        </div>
        <DialogFooter class="pt-2">
          <Button type="button" variant="outline" :disabled="saving" @click="emit('close')">{{
            t('action.cancel')
          }}</Button>
          <Button type="submit" :disabled="saving || !Object.keys(changes).length">{{
            t('action.save')
          }}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
