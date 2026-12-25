<script setup lang="ts">
/**
 * 比赛基本信息字段区（标题 / 头像 / 赛制 / 封榜 / 四个时间点 / 说明）。
 * 后台创建编辑与团队赛创建共用；页面壳、权限与提交动作留在各自页面。
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ImagePlus, Info, Loader2 } from '@lucide/vue'

import { uploadImage } from '@/api/files'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import DateTimeField from '@/components/common/DateTimeField.vue'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { TooltipHint } from '@/components/ui/tooltip'
import { message } from '@/utils/feedback'
import type { ContestRuleType } from '@/types'
import {
  CONTEST_TIME_FIELDS,
  type ContestBasicFormState,
  type ContestTimeKey,
} from './contest-form'

interface Props {
  /** 表单模型（父页面持有，字段由本组件就地更新） */
  form: ContestBasicFormState
  /** 字段 id 前缀，避免同页重复 */
  identifierLocked?: boolean
  idPrefix?: string
  /** 是否展示比赛头像（团队赛不展示） */
  showLogo?: boolean
  /** 是否展示封榜时间（团队赛不展示） */
  showFreeze?: boolean
  requiredHint?: string
  titleHint?: string
  ruleHint?: string
  timeHint?: string
}

const props = withDefaults(defineProps<Props>(), {
  idPrefix: 'contest',
  showLogo: true,
  showFreeze: true,
  requiredHint: '',
  titleHint: '',
  ruleHint: '',
  timeHint: '',
})

const { t } = useI18n()
const form = props.form

const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']
const MAX_IMAGE_BYTES = 5 * 1024 * 1024

const uploadingLogo = ref(false)
const logoInput = ref<HTMLInputElement>()

const infoColumnCount = computed(
  () => 1 + (props.showLogo ? 1 : 0) + (props.showFreeze ? 1 : 0),
)

const infoGridClass = computed(() => {
  if (infoColumnCount.value >= 3) return 'md:grid-cols-3'
  if (infoColumnCount.value === 2) return 'md:grid-cols-2'
  return ''
})

const ruleColumnClass = computed(() => (infoColumnCount.value === 1 ? 'max-w-[360px]' : ''))

/** 上一次自动填充的报名截止，用于判断用户是否手动改过 */
let autoRegEnd: number | null = null

/**
 * 报名区间自动填充：比赛起止时间都填好后，报名开始 = 当前时刻、报名截止 = 比赛结束。
 * 只填空字段，不覆盖用户已填的值；报名截止若仍是自动填的值，则跟随比赛结束更新。
 */
watch(
  () => [form.start, form.end] as const,
  ([start, end]) => {
    if (start == null || end == null) return
    if (form.regStart == null) form.regStart = Date.now()
    if (form.regEnd == null || form.regEnd === autoRegEnd) {
      form.regEnd = end
      autoRegEnd = end
    }
  },
)

function pickLogo(): void {
  logoInput.value?.click()
}

async function onLogoChange(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!IMAGE_TYPES.includes(file.type)) {
    message.error(t('common.imageTypeInvalid'))
    return
  }
  if (file.size > MAX_IMAGE_BYTES) {
    message.error(t('common.imageTooLarge'))
    return
  }
  uploadingLogo.value = true
  try {
    const result = await uploadImage(file)
    form.logo = result.url
    message.success(t('common.success'))
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.imageUploadFailed'))
  } finally {
    uploadingLogo.value = false
  }
}

function setRuleType(value: unknown): void {
  form.rule_type = String(value) as ContestRuleType
}

function setTime(key: ContestTimeKey, value: number | null): void {
  form[key] = value
}
</script>

<template>
  <div class="space-y-8">
    <section>
      <header class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-lg font-medium">{{ t('contests.wizard.basic') }}</h2>
        <slot name="actions" />
      </header>
      <p v-if="requiredHint" class="mt-1 text-sm leading-5 text-muted-foreground">
        {{ requiredHint }}
      </p>
      <div class="my-5 h-px bg-border" role="separator" />

      <div class="space-y-8">
        <div class="grid gap-2">
          <div class="flex items-center justify-between">
            <Label :for="`${idPrefix}-title`" class="text-sm font-medium">
              {{ t('contests.list.titleLabel') }}
              <span class="text-destructive">*</span>
            </Label>
            <span class="text-[11px] tabular-nums text-muted-foreground">
              {{ form.title.length }}/128
            </span>
          </div>
          <Input
            :id="`${idPrefix}-title`"
            :model-value="form.title"
            :maxlength="128"
            class="h-10 text-sm"
            @update:model-value="(value) => (form.title = String(value))"
          />
          <p v-if="titleHint" class="text-[13px] leading-5 text-muted-foreground">
            {{ titleHint }}
          </p>
        </div>

        <div class="grid gap-2 sm:max-w-[360px]">
          <Label :for="`${idPrefix}-visibility`" class="text-sm font-medium">
            {{ t('contests.invite.visibility') }}
          </Label>
          <Select v-model="form.visibility">
            <SelectTrigger :id="`${idPrefix}-visibility`" class="h-10 w-full text-sm">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="listed">{{ t('contests.invite.listed') }}</SelectItem>
              <SelectItem value="unlisted">{{ t('contests.invite.unlisted') }}</SelectItem>
            </SelectContent>
          </Select>
          <p class="text-[13px] leading-5 text-muted-foreground">
            {{ t('contests.invite.visibilityHint') }}
          </p>
        </div>

        <div class="grid items-start gap-6" :class="infoGridClass">
          <div v-if="showLogo" class="grid gap-2">
            <Label class="text-sm font-medium">{{ t('contests.list.logo') }}</Label>
            <div class="flex flex-wrap items-center gap-4">
              <BaseAvatar
                kind="contest"
                :src="form.logo"
                :name="form.title || null"
                :size="64"
                :round="false"
                :radius="12"
                bordered
              />
              <Button
                type="button"
                variant="outline"
                :disabled="uploadingLogo"
                @click="pickLogo"
              >
                <Loader2 v-if="uploadingLogo" class="size-4 animate-spin" />
                <ImagePlus v-else class="size-4" />
                {{ form.logo ? t('action.change') : t('action.upload') }}
              </Button>
              <input
                ref="logoInput"
                type="file"
                accept="image/jpeg,image/png,image/webp,image/gif"
                class="hidden"
                @change="onLogoChange"
              />
            </div>
            <p class="text-[13px] leading-5 text-muted-foreground">
              {{ t('contests.list.logoHint') }}
            </p>
          </div>

          <div class="grid gap-2" :class="ruleColumnClass">
            <Label class="h-5 text-sm font-medium">{{ t('contests.list.ruleType') }}</Label>
            <Select :model-value="form.rule_type" @update:model-value="setRuleType">
              <SelectTrigger class="h-9 w-full text-sm">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ACM">ACM</SelectItem>
                <SelectItem value="IOI">IOI</SelectItem>
              </SelectContent>
            </Select>
            <p v-if="ruleHint" class="text-[13px] leading-5 text-muted-foreground">
              {{ ruleHint }}
            </p>
          </div>

          <div v-if="showFreeze" class="grid gap-2">
            <div class="flex h-5 items-center gap-1.5">
              <Label class="text-sm font-medium">{{ t('contests.list.freezeAt') }}</Label>
              <TooltipHint :text="t('contests.list.freezeHint')">
                <span tabindex="0" class="inline-flex text-muted-foreground">
                  <Info class="size-3.5" />
                </span>
              </TooltipHint>
            </div>
            <DateTimeField v-model="form.freezeAt" />
            <p class="text-[13px] leading-5 text-muted-foreground">
              {{ t('contests.list.freezeHint') }}
            </p>
          </div>
        </div>
        <div class="grid max-w-xl gap-3">
          <div class="flex items-center gap-3">
            <Switch
              :id="`${idPrefix}-identifier`"
              :model-value="form.identifierPrompt != null"
              :disabled="identifierLocked"
              @update:model-value="form.identifierPrompt = $event ? '' : null"
            />
            <Label :for="`${idPrefix}-identifier`">{{ t('contests.identifier.enable') }}</Label>
          </div>
          <div v-if="form.identifierPrompt != null" class="grid gap-2">
            <Label :for="`${idPrefix}-identifier-prompt`">{{ t('contests.identifier.requirements') }}</Label>
            <Input
              :id="`${idPrefix}-identifier-prompt`"
              v-model="form.identifierPrompt"
              :disabled="identifierLocked"
              :maxlength="256"
              :placeholder="t('contests.identifier.example')"
            />
          </div>
          <p v-if="identifierLocked" class="text-xs text-muted-foreground">{{ t('contests.identifier.locked') }}</p>
        </div>
      </div>
    </section>

    <section>
      <div class="h-px bg-border" role="separator" />
      <h2 class="pt-8 text-lg font-medium">{{ t('contests.detail.schedule') }}</h2>
      <p v-if="timeHint" class="mt-1 text-sm leading-5 text-muted-foreground">
        {{ timeHint }}
      </p>
      <div class="my-5 h-px bg-border" role="separator" />
      <div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div v-for="field in CONTEST_TIME_FIELDS" :key="field.key" class="grid gap-2">
          <Label :for="`${idPrefix}-${field.key}`" class="text-sm font-medium">
            {{ t(field.label) }}
            <span class="text-destructive">*</span>
          </Label>
          <DateTimeField
            :id="`${idPrefix}-${field.key}`"
            :model-value="form[field.key]"
            @update:model-value="(value) => setTime(field.key, value)"
          />
        </div>
      </div>
    </section>

    <section>
      <div class="h-px bg-border" role="separator" />
      <h2 class="pt-8 text-lg font-medium">{{ t('contests.detail.about') }}</h2>
      <p class="mt-1 text-sm leading-5 text-muted-foreground">
        {{ t('contests.list.descLabel') }}
      </p>
      <div class="my-5 h-px bg-border" role="separator" />
      <MarkdownEditor
        v-model="form.description"
        :placeholder="t('contests.list.descLabel')"
        fixed-height="320px"
      />
    </section>
  </div>
</template>