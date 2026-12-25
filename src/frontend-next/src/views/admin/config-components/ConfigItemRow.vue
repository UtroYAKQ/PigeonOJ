<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { FileCode2, ImageIcon, ImagePlus } from '@lucide/vue'

import PasswordField from '@/components/auth/PasswordField.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { formatDateTime } from '@/utils/format'
import { isRenderableLogo } from '@/utils/logo'
import type { SystemConfigItem } from '@/types'
import { isSecretConfig, resolveEditorKind, selectOptionsFor } from './config-meta'
import LanguageRatios from './LanguageRatios.vue'

const props = withDefaults(
  defineProps<{
    item: SystemConfigItem
    saving?: boolean
  }>(),
  { saving: false },
)

const emit = defineEmits<{
  save: [value: unknown]
  edit: []
  refresh: []
}>()

const { t } = useI18n()

const kind = computed(() => resolveEditorKind(props.item, props.item.config_value))
const options = computed(() => selectOptionsFor(props.item.config_key))
const isSecret = computed(() => isSecretConfig(props.item.config_key))
const logoPreview = computed(() => {
  const value = props.item.config_value
  return typeof value === 'string' && isRenderableLogo(value) ? value : ''
})

const checked = ref(false)
const selected = ref('')
const switches = ref<Record<string, boolean>>({})
const textDraft = ref('')
const numberDraft = ref('')

function toSwitchMap(value: unknown): Record<string, boolean> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {}
  return Object.fromEntries(
    Object.entries(value as Record<string, unknown>).map(([key, enabled]) => [
      key,
      enabled === true,
    ]),
  )
}

function resetDraft(): void {
  const value = props.item.config_value
  checked.value = value === true
  selected.value = String(value ?? '')
  switches.value = kind.value === 'switches' ? toSwitchMap(value) : {}
  textDraft.value = typeof value === 'string' ? value : ''
  numberDraft.value = typeof value === 'number' ? String(value) : ''
}

resetDraft()

watch(
  () => props.item.config_value,
  () => resetDraft(),
  { deep: true },
)

watch(
  () => props.saving,
  (saving) => {
    if (!saving) resetDraft()
  },
)

function onBooleanChange(value: unknown): void {
  const next = Boolean(value)
  if (props.saving || next === checked.value) return
  checked.value = next
  emit('save', next)
}

function onSelectChange(value: string): void {
  if (props.saving || value === selected.value) return
  selected.value = value
  emit('save', value)
}

function switchLabel(key: string): string {
  if (props.item.config_key !== 'community.feature_switches') return key
  switch (key) {
    case 'post':
    case 'plaza':
      return t('config.communityFeatures.post')
    case 'comment':
    case 'comments':
      return t('config.communityFeatures.comment')
    case 'solution':
    case 'solutions':
      return t('config.communityFeatures.solution')
    default:
      return key
  }
}

function onSwitchToggle(key: string, enabled: boolean): void {
  if (props.saving) return
  const next = { ...switches.value, [key]: enabled }
  switches.value = next
  emit('save', next)
}

function commitText(): void {
  if (props.saving) return
  const current = typeof props.item.config_value === 'string' ? props.item.config_value : ''
  if (textDraft.value === current) return
  emit('save', textDraft.value)
}

function commitNumber(): void {
  if (props.saving) return
  const current = typeof props.item.config_value === 'number' ? props.item.config_value : 0
  const raw = numberDraft.value.trim()
  const next = raw === '' ? Number.NaN : Number(raw)
  if (!Number.isFinite(next)) {
    numberDraft.value = String(current)
    return
  }
  if (next === current) {
    numberDraft.value = String(current)
    return
  }
  numberDraft.value = String(next)
  emit('save', next)
}
</script>

<template>
  <div class="flex flex-col gap-2.5 py-4 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
    <div class="min-w-0 flex-1">
      <code class="break-all text-sm font-medium text-foreground">{{ item.config_key }}</code>
      <p v-if="item.description" class="mt-1 text-[13px] leading-5 text-muted-foreground">
        {{ item.description }}
      </p>
      <p
        class="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[12px] leading-4 text-muted-foreground/70"
      >
        <span>{{ t('config.updater') }}: {{ item.updated_by ?? '—' }}</span>
        <span aria-hidden="true">·</span>
        <span>{{ t('config.updatedAt') }}: {{ formatDateTime(item.updated_at) }}</span>
      </p>
    </div>

    <div class="flex w-full min-w-0 flex-col gap-2 sm:w-[360px] sm:shrink-0 sm:items-end sm:pt-0.5">
      <LanguageRatios v-if="kind === 'language-ratios'" @saved="emit('refresh')" />
      <div v-else-if="kind === 'boolean'" class="flex items-center gap-2.5">
        <span class="text-[12.5px] text-muted-foreground">
          {{ checked ? t('config.booleanOn') : t('config.booleanOff') }}
        </span>
        <Switch
          :model-value="checked"
          :disabled="saving"
          :aria-label="item.config_key"
          @update:model-value="onBooleanChange"
        />
      </div>

      <div v-else-if="kind === 'select'" class="w-full">
        <Select
          :model-value="selected"
          :disabled="saving"
          @update:model-value="(value) => onSelectChange(String(value))"
        >
          <SelectTrigger class="h-9 w-full text-[13px]" :aria-label="item.config_key">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="option in options" :key="option.value" :value="option.value">
              {{ option.label }}
            </SelectItem>
          </SelectContent>
        </Select>
      </div>

      <Input
        v-else-if="kind === 'number'"
        :model-value="numberDraft"
        type="number"
        min="0"
        class="h-9 text-sm tabular-nums sm:w-[160px]"
        :disabled="saving"
        :aria-label="item.config_key"
        @update:model-value="numberDraft = String($event)"
        @blur="commitNumber"
        @keydown.enter.prevent="commitNumber"
        @keydown.esc="resetDraft"
      />

      <template v-else-if="kind === 'text'">
        <PasswordField
          v-if="isSecret"
          :model-value="textDraft"
          class="h-9 text-[13px]"
          autocomplete="new-password"
          :disabled="saving"
          :aria-label="item.config_key"
          @update:model-value="textDraft = $event"
          @blur="commitText"
          @keydown.enter.prevent="commitText"
          @keydown.esc="resetDraft"
        />
        <Input
          v-else
          :model-value="textDraft"
          class="h-9 text-[13px]"
          :disabled="saving"
          :aria-label="item.config_key"
          @update:model-value="textDraft = String($event)"
          @blur="commitText"
          @keydown.enter.prevent="commitText"
          @keydown.esc="resetDraft"
        />
      </template>

      <div v-else-if="kind === 'switches'" class="w-full">
        <div
          v-if="Object.keys(switches).length"
          class="flex flex-wrap gap-x-5 gap-y-3 sm:justify-end"
          :class="saving ? 'pointer-events-none opacity-60' : ''"
        >
          <label
            v-for="(enabled, key) in switches"
            :key="key"
            class="flex items-center gap-2 text-[13px]"
            :class="saving ? 'cursor-default' : 'cursor-pointer'"
          >
            <Checkbox
              :model-value="enabled"
              :disabled="saving"
              :aria-label="switchLabel(String(key))"
              @update:model-value="(value) => onSwitchToggle(String(key), value === true)"
            />
            <span>{{ switchLabel(String(key)) }}</span>
          </label>
        </div>
        <p v-else class="text-[13px] text-muted-foreground sm:text-right">
          {{ t('common.noData') }}
        </p>
      </div>

      <Button
        v-else-if="kind === 'multiline'"
        variant="outline"
        size="sm"
        :disabled="saving"
        @click="emit('edit')"
      >
        <FileCode2 class="size-3.5" />
        {{ t('config.editTemplate') }}
      </Button>

      <div v-else-if="kind === 'image'" class="flex items-center gap-2.5">
        <span
          class="grid size-9 shrink-0 place-items-center overflow-hidden rounded-md border border-border bg-surface text-muted-foreground"
        >
          <img
            v-if="logoPreview"
            :src="logoPreview"
            alt=""
            class="size-full object-contain"
            decoding="async"
          />
          <ImageIcon v-else class="size-4" :stroke-width="1.6" />
        </span>
        <Button variant="outline" size="sm" :disabled="saving" @click="emit('edit')">
          <ImagePlus class="size-3.5" />
          {{ logoPreview ? t('config.changeLogo') : t('config.setLogo') }}
        </Button>
      </div>

      <Button v-else variant="outline" size="sm" :disabled="saving" @click="emit('edit')">
        {{ t('action.edit') }}
      </Button>
    </div>
  </div>
</template>
