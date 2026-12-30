<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Megaphone, Users, ShieldCheck } from '@lucide/vue'
import type { SystemNotice } from '@/api/inbox'
import { Button } from '@/components/ui/button'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{ notice: SystemNotice }>()
defineEmits<{ read: [] }>()
const { t } = useI18n()
const heading = computed(() => {
  const n = props.notice
  if (n.kind === 'system_notice') return n.title
  if (n.report_type)
    return t(`inbox.${n.kind}`, { type: t(`dictionary.reportType.${n.report_type}`) })
  return t(`inbox.${n.kind}`, { team: n.title })
})
</script>
<template>
  <article class="flex gap-3 py-4 text-sm">
    <div
      class="flex size-9 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground"
    >
      <component
        :is="notice.kind === 'system_notice' ? Megaphone : notice.report_type ? ShieldCheck : Users"
        class="size-4"
      />
    </div>
    <div class="min-w-0 flex-1">
      <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h3 class="break-words font-semibold [overflow-wrap:anywhere]">{{ heading }}</h3>
        <time class="ml-auto text-xs text-muted-foreground">{{
          formatDateTime(notice.created_at)
        }}</time>
        <span
          v-if="!notice.read_at"
          class="size-2 rounded-full bg-primary"
          :aria-label="t('inbox.new')"
        />
      </div>
      <p
        v-if="notice.content"
        class="mt-2 whitespace-pre-wrap leading-relaxed [overflow-wrap:anywhere]"
      >
        {{ notice.content }}
      </p>
      <div v-if="notice.team_id || !notice.read_at" class="mt-2 flex items-center gap-3">
        <RouterLink
          v-if="notice.team_id"
          :to="{ name: 'team-detail', params: { id: notice.team_id }, query: notice.kind === 'team_join_requested' ? { tab: 'invites' } : undefined }"
          class="text-primary"
          @click="$emit('read')"
          >{{ t(notice.kind === 'team_join_requested' ? 'inbox.reviewTeamApplications' : 'inbox.openTeam') }}</RouterLink
        >
        <Button
          v-if="!notice.read_at"
          size="sm"
          variant="ghost"
          class="h-7 px-2 text-xs text-muted-foreground"
          @click="$emit('read')"
          >{{ t('inbox.mark') }}</Button
        >
      </div>
    </div>
  </article>
</template>
