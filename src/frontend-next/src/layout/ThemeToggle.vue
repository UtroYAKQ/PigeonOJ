<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Moon, Sun } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { TooltipHint } from '@/components/ui/tooltip'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'

const appStore = useAppStore()
const userStore = useUserStore()
const saving = ref(false)
const { t } = useI18n()

const tip = computed(() => (appStore.isDark ? t('profile.light') : t('profile.dark')))

async function toggleTheme() {
  if (saving.value) return
  if (!userStore.isLoggedIn) {
    appStore.toggleTheme()
    return
  }
  if (!userStore.user) return
  const token = userStore.token
  const userId = userStore.user.id
  saving.value = true
  try {
    await userStore.updateProfile({ theme: appStore.isDark ? 'light' : 'dark' })
  } catch (error) {
    if (userStore.token === token && userStore.user?.id === userId) {
      message.error(error instanceof Error ? error.message : t('common.saveFailed'))
    }
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <TooltipHint :text="tip">
    <Button
      variant="ghost"
      size="icon-sm"
      :aria-label="t('profile.theme')"
      :disabled="saving || (userStore.isLoggedIn && !userStore.user)"
      @click="toggleTheme"
    >
      <Sun v-if="appStore.isDark" class="size-4" />
      <Moon v-else class="size-4" />
    </Button>
  </TooltipHint>
</template>
