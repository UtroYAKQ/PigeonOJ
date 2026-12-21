<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { languageRatios, type LanguageRatio } from '@/api/admin'
import { languageOptions } from '@/constants/languages'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { message } from '@/utils/feedback'

const { t } = useI18n()
const rows = ref<LanguageRatio[]>([])
const saving = ref(false)
const factors = ['time_ratio', 'memory_ratio'] as const

async function sync(save = false) {
  if (save && rows.value.some(row => factors.some(key => !(row[key] > 0 && row[key] <= 100)))) {
    message.error(t('config.invalidRatio'))
    return
  }
  saving.value = true
  try {
    rows.value = await languageRatios(save ? rows.value : undefined)
    if (save) message.success(t('config.ratiosSaved'))
  } catch (err) {
    message.error(err instanceof Error ? err.message : t('config.loadFailed'))
  } finally {
    saving.value = false
  }
}

onMounted(() => sync())
</script>

<template>
  <form class="mt-8 max-w-2xl" @submit.prevent="sync(true)">
    <h2 class="mb-4 text-lg font-medium">{{ t('config.ratios') }}</h2>
    <div class="grid grid-cols-[1.4fr_1fr_1fr] gap-x-3 gap-y-3 text-sm items-center">
      <span>{{ t('config.ratioLanguage') }}</span>
      <span>{{ t('config.timeRatio') }}</span>
      <span>{{ t('config.memoryRatio') }}</span>
      <span class="text-muted-foreground">{{ t('config.baseline') }}</span>
      <span class="px-3 tabular-nums">1 ×</span>
      <span class="px-3 tabular-nums">1 ×</span>
      <template v-for="row in rows" :key="row.language">
        <span>{{ languageOptions.find(opt => opt.value === row.language)?.label ?? row.language }}</span>
        <Input
          v-for="key in factors" :key="key" v-model.number="row[key]"
          type="number" step="any" min="0" max="100" required :disabled="saving"
          :aria-label="row.language + ' ' + t(key === 'time_ratio' ? 'config.timeRatio' : 'config.memoryRatio')"
        />
      </template>
    </div>
    <Button class="mt-5" type="submit" :disabled="saving || !rows.length">{{ t('action.save') }}</Button>
  </form>
</template>
