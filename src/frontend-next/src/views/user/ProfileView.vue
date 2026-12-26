<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
/**
 * 账户设置（/user/profile）：仿 shadcn 设置页的无框单列分区（标题 + 细分隔线）。
 * - 个人资料：昵称 / 签名 / 学校或机构，右上角保存；
 * - 编辑器设置：标题 + 当前摘要，点「编辑」弹窗配置；
 * - 账户与安全：SecuritySettingsSection 内三行（改密 / 换绑 / 注销）。
 */
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2, Moon, PenLine, Sun } from '@lucide/vue'

import ToneBadge from '@/components/common/ToneBadge.vue'
import IconActionButton from '@/components/common/IconActionButton.vue'
import { Button } from '@/components/ui/button'
import {

  Dialog,
  DialogContent,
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
import { Separator } from '@/components/ui/separator'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { EDITOR_THEME_OPTIONS } from '@/editor/editorThemeOptions'
import { EDITOR_FONT_OPTIONS, EDITOR_FONT_SIZES } from '@/constants/editorFonts'
import { useAppStore, type ThemeMode } from '@/stores/app'
import { setEditorTheme } from '@/composables/useEditorPreferences'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import SecuritySettingsSection from './components/SecuritySettingsSection.vue'
import UserSettingsShell from './components/UserSettingsShell.vue'

const { t } = useI18n()
const appStore = useAppStore()
const userStore = useUserStore()

const form = reactive({
  nickname: '',
  signature: '',
  affiliation: '',
  avatar_url: '',
  theme: 'light' as ThemeMode,
  editor_font_size: 14,
  editor_font_family: 'jetbrains-mono',
  editor_theme: 'default',
})

const saving = ref(false)
const appearanceOpen = ref(false)

watch(
  () => userStore.user,
  (value) => {
    if (!value) return
    form.nickname = value.nickname ?? ''
    form.signature = value.signature ?? ''
    form.affiliation = value.affiliation ?? ''
    form.avatar_url = value.avatar_url ?? ''
    form.theme = value.theme === 'dark' ? 'dark' : 'light'
    form.editor_font_size = value.editor_font_size ?? 14
    form.editor_font_family = value.editor_font_family ?? 'jetbrains-mono'
    form.editor_theme = value.editor_theme ?? 'default'
  },
  { immediate: true },
)


// A theme synced from another tab updates only a clean theme control.
// An unsaved local draft remains local until the user actually saves it.
watch(
  () => userStore.user?.theme,
  (value, previous) => {
    if (form.theme === (previous === 'dark' ? 'dark' : 'light')) {
      form.theme = value === 'dark' ? 'dark' : 'light'
    }
  },
)
watch(appearanceOpen, (open) => {
  if (!open && userStore.user) {
    form.theme = userStore.user.theme === 'dark' ? 'dark' : 'light'
    appStore.setThemeWithoutPersist(form.theme)
  }
})

const dirty = computed(() => {
  const value = userStore.user
  if (!value) return false
  return (
    form.nickname !== (value.nickname ?? '') ||
    form.signature !== (value.signature ?? '') ||
    form.affiliation !== (value.affiliation ?? '') ||
    form.avatar_url !== (value.avatar_url ?? '') ||
    form.theme !== (value.theme === 'dark' ? 'dark' : 'light') ||
    form.editor_font_size !== (value.editor_font_size ?? 14) ||
    form.editor_font_family !== (value.editor_font_family ?? 'jetbrains-mono') ||
    form.editor_theme !== (value.editor_theme ?? 'default')
  )
})

const themeLabel = computed(() => (form.theme === 'dark' ? t('profile.dark') : t('profile.light')))
const fontLabel = computed(() => {
  const option = EDITOR_FONT_OPTIONS.find((o) => o.value === form.editor_font_family)
  return option?.value === 'system' ? t('profile.fontSystem') : (option?.label ?? form.editor_font_family)
})

function onEditorThemeChange(value: unknown): void {
  form.editor_theme = String(value)
}

function onFontFamilyChange(value: unknown): void {
  form.editor_font_family = String(value)
}

function onFontSizeChange(value: unknown): void {
  form.editor_font_size = Number(value) || 14
}

function onThemeChange(value: unknown): void {
  const next: ThemeMode = String(value) === 'dark' ? 'dark' : 'light'
  form.theme = next
  appStore.setThemeWithoutPersist(next)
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
      affiliation: form.affiliation.trim() || null,
      avatar_url: form.avatar_url || null,
      theme: form.theme,
      editor_font_size: form.editor_font_size,
      editor_font_family: form.editor_font_family,
      editor_theme: form.editor_theme,
    })
    setEditorTheme(form.editor_theme)
    message.success(t('profile.saved'))
    appearanceOpen.value = false
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <UserSettingsShell>
    <div class="flex h-full min-h-0 flex-col gap-4 px-6">
      <!-- 个人资料 -->
      <section class="shrink-0 space-y-4">
        <div class="flex flex-row items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <h2 class="text-base font-semibold">{{ t('user.account') }}</h2>
            <ToneBadge v-if="dirty" tone="warning" :label="t('profile.unsaved')" />
          </div>
          <Button size="sm" :disabled="saving || !dirty" @click="onSave">
            <Loader2 v-if="saving" class="size-3.5 animate-spin" />
            {{ t('profile.saveChanges') }}
          </Button>
        </div>
        <div class="grid gap-4">
          <div class="grid gap-1.5">
            <Label for="profile-nickname" class="text-[13px] font-medium">
              {{ t('profile.nickname') }}
            </Label>
            <Input
              id="profile-nickname"
              v-model="form.nickname"
              type="text"
              autocomplete="off"
              maxlength="64"
              class="h-9 text-[13px]"
            />
          </div>
          <div class="grid gap-1.5">
            <Label for="profile-signature" class="text-[13px] font-medium">
              {{ t('profile.signature') }}
            </Label>
            <Input
              id="profile-signature"
              v-model="form.signature"
              type="text"
              autocomplete="off"
              maxlength="255"
              :placeholder="t('profile.signatureHint')"
              class="h-9 text-[13px]"
            />
          </div>
          <div class="grid gap-1.5">
            <Label for="profile-affiliation" class="text-[13px] font-medium">
              {{ t('profile.affiliation') }}
            </Label>
            <Input
              id="profile-affiliation"
              v-model="form.affiliation"
              type="text"
              autocomplete="off"
              maxlength="80"
              aria-describedby="profile-affiliation-hint"
              class="h-9 text-[13px]"
            />
            <p id="profile-affiliation-hint" class="text-xs text-muted-foreground">
              {{ t('profile.affiliationHint') }}
            </p>
          </div>
        </div>
      </section>

      <Separator />

      <!-- 编辑器设置 -->
      <section class="shrink-0 space-y-2">
        <div class="flex flex-row items-center justify-between gap-2">
          <div class="min-w-0">
            <h2 class="text-base font-semibold">{{ t('profile.editorSettings') }}</h2>
            <OverflowText class="mt-1 text-sm text-muted-foreground" :text="`${themeLabel} · ${fontLabel}`" />
          </div>
          <IconActionButton :icon="PenLine" :label="t('action.edit')" @click="appearanceOpen = true" />
        </div>
      </section>

      <Separator />

      <!-- 账户与安全 -->
      <section class="flex min-h-0 flex-1 flex-col space-y-2">
        <h2 class="shrink-0 text-base font-semibold">{{ t('security.accountSecurity') }}</h2>
        <div class="min-h-0 flex-1">
          <SecuritySettingsSection />
        </div>
      </section>
    </div>

    <!-- 编辑器设置弹窗 -->
    <Dialog v-model:open="appearanceOpen">
      <DialogContent class="sm:max-w-[520px]">
        <DialogHeader>
          <div class="flex items-center gap-2">
            <DialogTitle class="text-[15px]">{{ t('profile.editorSettings') }}</DialogTitle>
            <ToneBadge v-if="dirty" tone="warning" :label="t('profile.unsaved')" />
          </div>
        </DialogHeader>
        <div class="grid gap-4">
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
            <Select
              :model-value="String(form.editor_font_size)"
              @update:model-value="onFontSizeChange"
            >
              <SelectTrigger class="h-9 w-[140px] text-[13px]">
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
            <Select :model-value="form.editor_theme" @update:model-value="onEditorThemeChange">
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
          <Button variant="outline" size="sm" :disabled="saving" @click="appearanceOpen = false">
            {{ t('action.cancel') }}
          </Button>
          <Button size="sm" :disabled="saving || !dirty" @click="onSave">
            <Loader2 v-if="saving" class="size-3.5 animate-spin" />
            {{ t('profile.saveChanges') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </UserSettingsShell>
</template>