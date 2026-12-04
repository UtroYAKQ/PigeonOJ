<script setup lang="ts">
/**
 * 个人资料（/user/profile）：头像上传 / 昵称 / 签名 / 主题。
 * 主题选择即时联动 app store（html.dark + 本地持久化），保存时随资料写回用户偏好。
 */
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2, Moon, Sun } from '@lucide/vue'

import ToneBadge from '@/components/common/ToneBadge.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { EDITOR_THEME_OPTIONS } from '@/editor/editorThemeOptions'
import { EDITOR_FONT_OPTIONS, EDITOR_FONT_SIZES } from '@/constants/editorFonts'
import { useAppStore, type ThemeMode } from '@/stores/app'
import { setEditorTheme } from '@/composables/useEditorPreferences'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import UserSettingsShell from './components/UserSettingsShell.vue'

const { t } = useI18n()
const appStore = useAppStore()
const userStore = useUserStore()

const form = reactive({
  nickname: '',
  signature: '',
  avatar_url: '',
  theme: 'light' as ThemeMode,
  editor_font_size: 14,
  editor_font_family: 'jetbrains-mono',
  editor_theme: 'default',
})

function onEditorThemeChange(value: unknown): void {
  form.editor_theme = String(value)
}

const saving = ref(false)


watch(
  () => userStore.user,
  (value) => {
    if (!value) return
    form.nickname = value.nickname ?? ''
    form.signature = value.signature ?? ''
    form.avatar_url = value.avatar_url ?? ''
    form.theme = value.theme === 'dark' ? 'dark' : 'light'
    form.editor_font_size = value.editor_font_size ?? 14
    form.editor_font_family = value.editor_font_family ?? 'jetbrains-mono'
    form.editor_theme = value.editor_theme ?? 'default'
  },
  { immediate: true },
)

const dirty = computed(() => {
  const value = userStore.user
  if (!value) return false
  return (
    form.nickname !== (value.nickname ?? '') ||
    form.signature !== (value.signature ?? '') ||
    form.avatar_url !== (value.avatar_url ?? '') ||
    form.theme !== (value.theme === 'dark' ? 'dark' : 'light') ||
    form.editor_font_size !== (value.editor_font_size ?? 14) ||
    form.editor_font_family !== (value.editor_font_family ?? 'jetbrains-mono') ||
    form.editor_theme !== (value.editor_theme ?? 'default')
  )
})

function onFontFamilyChange(value: unknown): void {
  form.editor_font_family = String(value)
}

function onFontSizeChange(value: unknown): void {
  form.editor_font_size = Number(value) || 14
}

function onThemeChange(value: unknown): void {
  const next: ThemeMode = String(value) === 'dark' ? 'dark' : 'light'
  form.theme = next
  // 即时预览：与顶栏主题切换共用 app store 的呈现与持久化逻辑
  appStore.setTheme(next)
}


async function onSave(): Promise<void> {
  if (!form.nickname.trim()) {
    message.warning(t('profile.nicknameRequired'))
    return
  }
  saving.value = true
  try {
    await userStore.updateProfile({
      nickname: form.nickname.trim(),
      signature: form.signature.trim() || null,
      avatar_url: form.avatar_url || null,
      theme: form.theme,
      editor_font_size: form.editor_font_size,
      editor_font_family: form.editor_font_family,
      editor_theme: form.editor_theme,
    })
    setEditorTheme(form.editor_theme)
    message.success(t('profile.saved'))
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <UserSettingsShell>
    <div class="space-y-4">
      <Card>
        <header
          class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-3.5"
        >
          <h2 class="text-[14px] font-semibold">{{ t('profile.title') }}</h2>
          <div class="flex items-center gap-2">
            <ToneBadge v-if="dirty" tone="warning" :label="t('profile.unsaved')" />
            <Button size="sm" class="h-8" :disabled="saving || !dirty" @click="onSave">
              <Loader2 v-if="saving" class="size-3.5 animate-spin" />
              {{ t('profile.saveChanges') }}
            </Button>
          </div>
        </header>

        <div
          class="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-border px-5 py-2.5 text-[12px] text-muted-foreground"
        >
          <span>{{ t('profile.email') }}：{{ userStore.user?.email }}</span>
          <ToneBadge
            v-if="userStore.user?.email_verified"
            tone="success"
            :label="t('profile.verified')"
          />
          <ToneBadge v-else tone="warning" :label="t('profile.unverified')" />
          <span>
            {{ t('profile.createdAt') }}：{{ formatDateTime(userStore.user?.created_at) }}
          </span>
        </div>

        <form class="space-y-4 px-5 py-4" @submit.prevent="onSave">
          <div class="grid gap-1.5">
            <div class="flex items-center justify-between">
              <Label for="profile-nickname" class="text-[12.5px]">{{ t('profile.nickname') }}</Label>
              <span class="text-[11px] tabular-nums text-muted-foreground">
                {{ form.nickname.length }}/64
              </span>
            </div>
            <Input
              id="profile-nickname"
              v-model="form.nickname"
              maxlength="64"
              class="h-9 text-[13px]"
            />
          </div>

          <div class="grid gap-1.5">
            <div class="flex items-center justify-between">
              <Label for="profile-signature" class="text-[12.5px]">
                {{ t('profile.signature') }}
              </Label>
              <span class="text-[11px] tabular-nums text-muted-foreground">
                {{ form.signature.length }}/255
              </span>
            </div>
            <Input
              id="profile-signature"
              v-model="form.signature"
              maxlength="255"
              :placeholder="t('profile.signatureHint')"
              class="h-9 text-[13px]"
            />
          </div>

          <div class="grid gap-1.5">
            <Label class="text-[12.5px]">{{ t('profile.theme') }}</Label>
            <Tabs :model-value="form.theme" @update:model-value="onThemeChange">
              <TabsList class="w-fit">
                <TabsTrigger value="light" class="gap-1.5 px-3 text-[12.5px]">
                  <Sun class="size-3.5" />
                  {{ t('profile.light') }}
                </TabsTrigger>
                <TabsTrigger value="dark" class="gap-1.5 px-3 text-[12.5px]">
                  <Moon class="size-3.5" />
                  {{ t('profile.dark') }}
                </TabsTrigger>
              </TabsList>
            </Tabs>
          </div>

          <div class="grid gap-1.5">
            <Label class="text-[12.5px]">{{ t('profile.editorFontFamily') }}</Label>
            <Select :model-value="form.editor_font_family" @update:model-value="onFontFamilyChange">
              <SelectTrigger class="h-9 w-[220px] text-[13px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="option in EDITOR_FONT_OPTIONS" :key="option.value" :value="option.value">
                  {{ option.value === 'system' ? t('profile.fontSystem') : option.label }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div class="grid gap-1.5">
            <Label class="text-[12.5px]">{{ t('profile.editorFontSize') }}</Label>
            <Select :model-value="String(form.editor_font_size)" @update:model-value="onFontSizeChange">
              <SelectTrigger class="h-9 w-[110px] text-[13px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="size in EDITOR_FONT_SIZES" :key="size" :value="String(size)">
                  {{ size }} px
                </SelectItem>
              </SelectContent>
            </Select>
            <p class="text-[12px] leading-5 text-muted-foreground">
              {{ t('profile.editorFontHint') }}
            </p>
          </div>

          <div class="grid gap-1.5">
            <Label class="text-[12.5px]">{{ t('profile.editorTheme') }}</Label>
            <Select :model-value="form.editor_theme" @update:model-value="onEditorThemeChange">
              <SelectTrigger class="h-9 w-[220px] text-[13px]">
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
            <p class="text-[12px] leading-5 text-muted-foreground">
              {{ t('profile.editorThemeHint') }}
            </p>
          </div>
        </form>
      </Card>
    </div>
  </UserSettingsShell>
</template>
