<script setup lang="ts">
import { ListChecks } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Button } from '@/components/ui/button'

defineProps<{ id: string; title: string }>()
const { t } = useI18n()
</script>

<template>
  <Button as-child variant="outline" size="sm">
    <RouterLink
      :to="{ name: 'admin-homework-detail', params: { id }, query: { tab: 'progress' } }"
      :aria-label="t('adminHomework.openReportFor', { title })"
    >
      <ListChecks aria-hidden="true" />
      {{ t('adminHomework.reportAction') }}
    </RouterLink>
  </Button>
</template>
