<script setup lang="ts">
import { reactive, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { EDITOR_FONT_OPTIONS, EDITOR_FONT_SIZES } from '@/constants/editorFonts'
import type { EditorPreferences } from '@/editor/editorPreferences'
import { EDITOR_THEME_OPTIONS, isEditorThemeValue } from '@/editor/editorThemeOptions'

const props = defineProps<{
  preferences: EditorPreferences
  saving?: boolean
}>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{
  save: [preferences: EditorPreferences]
  preview: [preferences: EditorPreferences]
}>()

const { t } = useI18n()
const draft = reactive<EditorPreferences>({ ...props.preferences })

watch(open, (value) => {
  if (value) Object.assign(draft, props.preferences)
})

function emitPreview(): void {
  emit('preview', { ...draft })
}

function onThemeChange(value: unknown): void {
  if (!isEditorThemeValue(value)) return
  draft.theme = value
  emitPreview()
}

function onFontFamilyChange(value: unknown): void {
  draft.fontFamily = String(value)
  emitPreview()
}

function onFontSizeChange(value: unknown): void {
  const size = Number(value)
  if (!Number.isFinite(size)) return
  draft.fontSize = size
  emitPreview()
}

function onSave(): void {
  emit('save', { ...draft })
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-[380px]">
      <DialogHeader>
        <DialogTitle class="text-[15px]">{{ t('problems.detail.editorSettings') }}</DialogTitle>
      </DialogHeader>

      <div class="grid gap-4">
        <div class="grid gap-1.5">
          <Label class="text-[12.5px]">{{ t('profile.editorFontFamily') }}</Label>
          <Select :model-value="draft.fontFamily" @update:model-value="onFontFamilyChange">
            <SelectTrigger class="h-9 w-full text-[13px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem
                v-for="option in EDITOR_FONT_OPTIONS"
                :key="option.value"
                :value="option.value"
              >
                {{ option.value === 'system' ? t('profile.fontSystem') : option.label }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div class="grid gap-1.5">
          <Label class="text-[12.5px]">{{ t('profile.editorFontSize') }}</Label>
          <Select :model-value="String(draft.fontSize)" @update:model-value="onFontSizeChange">
            <SelectTrigger class="h-9 w-full text-[13px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="size in EDITOR_FONT_SIZES" :key="size" :value="String(size)">
                {{ size }} px
              </SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div class="grid gap-1.5">
          <Label class="text-[12.5px]">{{ t('profile.editorTheme') }}</Label>
          <Select :model-value="draft.theme" @update:model-value="onThemeChange">
            <SelectTrigger class="h-9 w-full text-[13px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem
                v-for="option in EDITOR_THEME_OPTIONS"
                :key="option.value"
                :value="option.value"
              >
                {{ option.value === 'default' ? t('profile.editorThemeDefault') : option.label }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      <DialogFooter class="gap-2">
        <Button variant="outline" class="h-9" :disabled="saving" @click="open = false">
          {{ t('action.cancel') }}
        </Button>
        <Button class="h-9" :disabled="saving" @click="onSave">
          <Loader2 v-if="saving" class="size-4 animate-spin" />
          {{ t('action.save') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>