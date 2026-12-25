<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import { Skeleton } from '@/components/ui/skeleton'

defineProps<{ variant: 'overview' | 'form' | 'board'; embedded?: boolean }>()
const { t } = useI18n()
</script>

<template>
  <div role="status" class="min-w-0 flex-1 space-y-3">
    <span class="sr-only">{{ t('common.loading') }}</span>
    <template v-if="variant === 'overview'">
      <Skeleton class="h-5 w-64 max-w-full" />
      <Skeleton class="h-9 w-[34rem] max-w-full" />
      <Skeleton class="h-14 w-full" />
      <div class="grid gap-3 lg:grid-cols-[minmax(0,3fr)_minmax(280px,2fr)]">
        <Skeleton class="h-56 lg:h-72" />
        <div class="space-y-3">
          <Skeleton class="h-36" />
          <Skeleton class="h-32" />
        </div>
      </div>
    </template>
    <template v-else-if="variant === 'form'">
      <div class="mt-5 space-y-8" aria-hidden="true">
        <section>
          <header class="flex flex-wrap items-center justify-between gap-2">
            <Skeleton class="h-7 w-24" />
            <Skeleton v-if="embedded" class="h-9 w-14" />
          </header>
          <!-- 仅用不可见的原提示文字决定换行高度，避免窄屏和切换语言时布局跳动。 -->
          <Skeleton class="mt-1 form-hint-skeleton text-sm" :data-hint="t('contests.wizard.requiredHint')" />
          <div class="my-5 h-px bg-border" />
          <div class="space-y-8">
            <div class="grid gap-2">
              <div class="flex items-center justify-between">
                <Skeleton class="h-4 w-20" />
                <Skeleton class="h-4 w-10" />
              </div>
              <Skeleton class="h-10 w-full" />
              <Skeleton class="form-hint-skeleton" :data-hint="t('contests.wizard.titleHint')" />
            </div>
            <div class="grid gap-2 sm:max-w-[360px]">
              <Skeleton class="h-4 w-20" />
              <Skeleton class="h-10 w-full" />
              <Skeleton class="form-hint-skeleton" :data-hint="t('contests.invite.visibilityHint')" />
            </div>
            <div class="grid items-start gap-6 md:grid-cols-3">
              <div class="grid gap-2">
                <Skeleton class="h-4 w-20" />
                <div class="flex flex-wrap items-center gap-4">
                  <Skeleton class="size-16 rounded-xl" />
                  <Skeleton class="h-9 w-16" />
                </div>
                <Skeleton class="form-hint-skeleton" :data-hint="t('contests.list.logoHint')" />
              </div>
              <div class="grid gap-2">
                <Skeleton class="h-5 w-16" />
                <Skeleton class="h-9 w-full" />
                <Skeleton class="form-hint-skeleton" :data-hint="t('contests.wizard.ruleHint')" />
              </div>
              <div class="grid gap-2">
                <Skeleton class="h-5 w-20" />
                <Skeleton class="h-9 w-full" />
                <Skeleton class="form-hint-skeleton" :data-hint="t('contests.list.freezeHint')" />
              </div>
            </div>
            <div class="flex items-center gap-3">
              <Skeleton class="h-6 w-10 rounded-full" />
              <Skeleton class="h-4 w-24" />
            </div>
          </div>
        </section>

        <section>
          <div class="h-px bg-border" />
          <Skeleton class="mt-8 h-7 w-24" />
          <Skeleton class="mt-1 form-hint-skeleton text-sm" :data-hint="t('contests.wizard.timeHint')" />
          <div class="my-5 h-px bg-border" />
          <div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div v-for="i in 4" :key="i" class="grid gap-2">
              <Skeleton class="h-5 w-24" />
              <Skeleton class="h-9 w-full" />
            </div>
          </div>
        </section>

        <section>
          <div class="h-px bg-border" />
          <Skeleton class="mt-8 h-7 w-20" />
          <Skeleton class="mt-1 form-hint-skeleton text-sm" :data-hint="t('contests.list.descLabel')" />
          <div class="my-5 h-px bg-border" />
          <div class="overflow-hidden rounded-md border border-border">
            <div class="flex flex-wrap gap-1 border-b border-border p-1">
              <Skeleton v-for="i in 11" :key="i" class="size-6" />
              <Skeleton class="ml-auto size-6" />
            </div>
            <Skeleton class="m-3 h-4 w-2/5" />
            <div class="h-[280px]" />
          </div>
        </section>
      </div>
    </template>
    <template v-else>
      <Skeleton class="h-9 w-full" />
      <Skeleton v-for="i in 6" :key="i" class="h-7 w-full" />
    </template>
  </div>
</template>

<style scoped>
.form-hint-skeleton {
  width: fit-content;
  max-width: 100%;
  font-size: 13px;
  line-height: 20px;
}
.form-hint-skeleton.text-sm {
  font-size: 14px;
}
.form-hint-skeleton::before {
  content: attr(data-hint);
  visibility: hidden;
}
</style>
