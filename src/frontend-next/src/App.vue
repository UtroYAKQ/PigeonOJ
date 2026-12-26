<script setup lang="ts">
import { onMounted, watch } from 'vue'
import { useEventListener } from '@vueuse/core'

import ConfirmDialogHost from '@/components/feedback/ConfirmDialogHost.vue'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import { refreshDocumentTitle } from '@/router'
import { useAppStore, readSharedTheme, THEME_SYNC_STORAGE_KEY } from '@/stores/app'
import { useUserStore } from '@/stores/user'
import { LOCALE_STORAGE_KEY, syncLocale } from '@/i18n'

const appStore = useAppStore()
const userStore = useUserStore()

useEventListener(window, 'storage', (event: StorageEvent) => {
  if (event.storageArea !== localStorage) return
  if (event.key === LOCALE_STORAGE_KEY || event.key === null) {
    void syncLocale()
  }
  if (event.key !== THEME_SYNC_STORAGE_KEY) return
  const pref = readSharedTheme()
  if (!pref || !userStore.initialized) return
  const owner = userStore.isLoggedIn ? userStore.user?.id : null
  if (owner === undefined || pref.owner !== owner) return
  // A profile draft must not be overwritten by a whole-user replacement here.
  const mode = appStore.applySharedTheme(pref.mode, owner, pref.updatedAt)
  if (userStore.user && owner !== null) userStore.user.theme = mode
})

onMounted(() => {
  appStore.loadSiteConfig()
})

watch(
  () => appStore.siteConfig.name,
  () => refreshDocumentTitle(),
)
</script>

<template>
  <TooltipProvider :ignore-non-keyboard-focus="true">
    <div class="min-h-dvh bg-background text-foreground">
      <router-view />
    </div>
  </TooltipProvider>
  <Toaster position="top-center" :duration="3200" :theme="appStore.isDark ? 'dark' : 'light'" />
  <ConfirmDialogHost />
</template>
