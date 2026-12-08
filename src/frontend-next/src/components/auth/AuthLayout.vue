<script setup lang="ts">
/**
 * 登录 / 注册共用壳：左栏品牌视觉（波浪面板 + 信号点阵 + 像素字标），右栏表单。
 * 视觉层整页平铺，<1280px 收起左栏只留表单，窄屏首屏不做重动画。
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import AuthPixelWordmark from '@/components/auth/AuthPixelWordmark.vue'
import AuthSignalField from '@/components/auth/AuthSignalField.vue'
import AuthWaveScene from '@/components/auth/AuthWaveScene.vue'
import BrandMark from '@/layout/BrandMark.vue'
import { useAppStore } from '@/stores/app'

defineProps<{ title: string; subtitle?: string }>()

const appStore = useAppStore()
const { t } = useI18n()
const siteName = computed(() => appStore.siteName)
</script>

<template>
  <div
    class="relative grid min-h-dvh bg-background text-foreground xl:grid-cols-[minmax(0,7fr)_minmax(0,3fr)]"
  >
    <AuthWaveScene class="hidden xl:block" />

    <aside class="relative hidden min-h-dvh flex-col px-14 pb-12 pt-9 xl:flex">
      <AuthSignalField />

      <router-link
        to="/"
        class="relative z-10 flex w-fit items-center gap-2.5 text-sm font-semibold"
      >
        <BrandMark size="sm" />
        <span>{{ siteName }}</span>
      </router-link>

      <div class="pointer-events-none absolute inset-0 z-10 grid place-items-center px-10">
        <AuthPixelWordmark
          :text="siteName.toUpperCase()"
          class="h-[clamp(112px,13vh,136px)] w-full max-w-[520px]"
        />
      </div>

      <p class="relative z-10 mt-auto text-[11.5px] text-muted-foreground">
        {{ siteName }} · {{ t('app.tagline') }}
      </p>
    </aside>

    <main class="relative flex flex-col px-6 py-10 sm:px-10 xl:min-h-dvh xl:py-8 xl:pl-16 xl:pr-14">
      <router-link
        to="/"
        class="flex w-fit items-center gap-2.5 text-[13.5px] font-semibold xl:hidden"
      >
        <BrandMark size="sm" />
        <span>{{ siteName }}</span>
      </router-link>

      <div class="fade-in m-auto w-full max-w-[336px]">
        <header>
          <h1 class="text-[26px] font-semibold leading-tight tracking-tight">{{ title }}</h1>
          <p v-if="subtitle" class="mt-2 text-[13px] leading-6 text-muted-foreground">
            {{ subtitle }}
          </p>
        </header>
        <slot />
      </div>
    </main>
  </div>
</template>
