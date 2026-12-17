<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { homeworkApi, type Homework } from '@/api/homework'
import { listTeamProblemSets } from '@/api/teams'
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
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { message } from '@/utils/feedback'
import type { ProblemSetSummary } from '@/types'

const props = defineProps<{ open: boolean; teamId: string }>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  created: [homework: Homework]
}>()

const { t } = useI18n()

const sets = ref<ProblemSetSummary[]>([])
const setsLoading = ref(false)
const submitting = ref(false)
const form = reactive({
  title: '',
  set_id: '',
  instructions: '',
  starts_at: null as number | null,
  due_at: null as number | null,
  allow_late: false,
  show_editorial: false,
})
let setsSeq = 0

function reset(): void {
  form.title = ''
  form.set_id = ''
  form.instructions = ''
  form.starts_at = null
  form.due_at = null
  form.allow_late = false
  form.show_editorial = false
}

async function loadSets(): Promise<void> {
  const seq = ++setsSeq
  setsLoading.value = true
  sets.value = []
  try {
    const options: ProblemSetSummary[] = []
    for (let n = 1; ; n++) {
      const result = await listTeamProblemSets(props.teamId, {
        page: n,
        page_size: 100,
        status: 'active',
      })
      if (seq !== setsSeq) return
      options.push(...result.items)
      if (!result.items.length || options.length >= result.total) break
    }
    sets.value = options
  } catch (error) {
    if (seq !== setsSeq) return
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (seq === setsSeq) setsLoading.value = false
  }
}

watch(
  () => props.open,
  (open) => {
    if (!open) return
    reset()
    submitting.value = false
    void loadSets()
  },
)

function close(): void {
  if (submitting.value) return
  emit('update:open', false)
}

function onOpenChange(value: boolean): void {
  if (submitting.value) return
  emit('update:open', value)
}

async function submit(): Promise<void> {
  if (submitting.value) return
  if (!form.title.trim()) {
    message.warning(t('teams.hw.nameRequired'))
    return
  }
  if (!form.set_id) {
    message.warning(t('teams.hw.setRequired'))
    return
  }
  const due = form.due_at
  if (due == null || due <= Math.max(Date.now(), form.starts_at ?? 0)) {
    message.warning(t('teams.hw.badDate'))
    return
  }
  submitting.value = true
  try {
    const created = await homeworkApi(props.teamId).create({
      title: form.title.trim(),
      set_id: form.set_id,
      instructions: form.instructions.trim(),
      starts_at: form.starts_at ? new Date(form.starts_at).toISOString() : null,
      due_at: new Date(due).toISOString(),
      allow_late: form.allow_late,
      show_editorial: form.show_editorial,
    })
    message.success(t('teams.hw.createSuccess'))
    emit('created', created)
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
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-[560px]">
      <DialogHeader>
        <DialogTitle>{{ t('teams.hw.create') }}</DialogTitle>
        <DialogDescription>{{ t('teams.hw.confirm') }}</DialogDescription>
      </DialogHeader>

      <form class="grid gap-4" @submit.prevent="submit">
        <div class="grid gap-1.5">
          <Label for="hw-create-title" class="text-[13px]">
            {{ t('teams.hw.name') }}
            <span class="text-destructive">*</span>
          </Label>
          <Input
            id="hw-create-title"
            v-model="form.title"
            :maxlength="128"
            :placeholder="t('teams.hw.namePlaceholder')"
            class="h-9 text-[13px]"
          />
        </div>

        <div class="grid gap-1.5">
          <Label for="hw-create-set" class="text-[13px]">
            {{ t('teams.hw.source') }}
            <span class="text-destructive">*</span>
          </Label>
          <Select v-model="form.set_id">
            <SelectTrigger
              id="hw-create-set"
              class="h-9 w-full text-[13px]"
              :disabled="setsLoading || !sets.length"
            >
              <SelectValue
                :placeholder="
                  setsLoading
                    ? t('common.loading')
                    : t(sets.length ? 'teams.hw.pick' : 'teams.hw.noSets')
                "
              />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="item in sets" :key="item.id" :value="item.id">
                {{ item.title }} · {{ t('teams.space.itemCount', { count: item.item_count }) }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div class="grid gap-4 sm:grid-cols-2">
          <div class="grid content-start gap-1.5">
            <Label for="hw-create-start" class="text-[13px]">{{ t('teams.hw.start') }}</Label>
            <DateTimeField id="hw-create-start" v-model="form.starts_at" />
            <p class="text-[12px] leading-5 text-muted-foreground">
              {{ t('teams.hw.startOptional') }}
            </p>
          </div>
          <div class="grid content-start gap-1.5">
            <Label for="hw-create-due" class="text-[13px]">
              {{ t('teams.hw.due') }}
              <span class="text-destructive">*</span>
            </Label>
            <DateTimeField id="hw-create-due" v-model="form.due_at" />
          </div>
        </div>

        <div class="grid gap-1.5">
          <Label for="hw-create-instructions" class="text-[13px]">
            {{ t('teams.hw.instructions') }}
          </Label>
          <Textarea
            id="hw-create-instructions"
            v-model="form.instructions"
            :maxlength="4000"
            :placeholder="t('teams.hw.instructionsPlaceholder')"
            class="min-h-[96px] text-[13px]"
          />
        </div>

        <div class="grid gap-3">
          <div
            class="flex items-start justify-between gap-4 rounded-md border border-border px-3 py-2.5"
          >
            <div class="min-w-0">
              <Label for="hw-create-allow-late" class="text-[13px]">
                {{ t('teams.hw.allow') }}
              </Label>
              <p class="mt-1 text-[12px] leading-5 text-muted-foreground">
                {{ t('teams.hw.allowLateHint') }}
              </p>
            </div>
            <Switch id="hw-create-allow-late" v-model="form.allow_late" class="mt-0.5" />
          </div>
          <div
            class="flex items-start justify-between gap-4 rounded-md border border-border px-3 py-2.5"
          >
            <div class="min-w-0">
              <Label for="hw-create-editorial" class="text-[13px]">
                {{ t('teams.hw.editorial') }}
              </Label>
              <p class="mt-1 text-[12px] leading-5 text-muted-foreground">
                {{ t('teams.hw.editorialHint') }}
              </p>
            </div>
            <Switch id="hw-create-editorial" v-model="form.show_editorial" class="mt-0.5" />
          </div>
        </div>

        <DialogFooter>
          <Button type="button" variant="outline" size="sm" :disabled="submitting" @click="close">
            {{ t('action.cancel') }}
          </Button>
          <Button type="submit" size="sm" :disabled="submitting || setsLoading">
            <Loader2 v-if="submitting" class="size-3.5 animate-spin" />
            {{ t('teams.hw.create') }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
