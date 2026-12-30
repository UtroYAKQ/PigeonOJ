<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { useI18n } from 'vue-i18n'
import { Users } from '@lucide/vue'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import EntityCard from '@/components/common/EntityCard.vue'
import TeamRoleBadge from '@/components/teams/TeamRoleBadge.vue'
import { formatDate } from '@/utils/format'
import type { TeamSummary } from '@/types'

defineProps<{
  team: TeamSummary
  mineOnly: boolean
  applied: boolean
}>()

const emit = defineEmits<{ open: [team: TeamSummary] }>()

const { t } = useI18n()
</script>

<template>
  <EntityCard @select="emit('open', team)">
    <div class="flex items-center gap-3">
      <BaseAvatar
        kind="team"
        :src="team.avatar_url"
        :name="team.name"
        :size="36"
        :round="false"
        :radius="8"
        bordered
        class="shrink-0"
      />
      <div class="min-w-0 flex-1">
        <h3 class="text-[14px] font-semibold leading-5"><OverflowText :text="team.name" :focusable="false" /></h3>
        <div class="mt-1 flex min-h-5 flex-wrap items-center gap-1.5">
          <TeamRoleBadge v-if="team.my_role" :role="team.my_role" />
        </div>
      </div>
      <span
        v-if="(team.my_role === 'creator' || team.my_role === 'admin') && (team.pending_application_count ?? 0) > 0"
        class="size-2 shrink-0 self-start rounded-full bg-destructive"
        :title="t('teams.pendingApplications', { count: team.pending_application_count })"
        :aria-label="t('teams.pendingApplications', { count: team.pending_application_count })"
        role="status"
      />
    </div>

    <div class="mt-2.5 flex items-center gap-1.5 text-[12px] tabular-nums text-muted-foreground">
      <Users class="size-3.5 shrink-0" aria-hidden="true" />
      <span>{{ t('teams.list.memberCountValue', { count: team.member_count }) }}</span>
    </div>

    <div
      class="mt-auto flex items-center justify-end border-t border-border pt-2.5 text-[11px] tabular-nums text-muted-foreground"
    >
      <OverflowText class="truncate" :text="t('common.createdAtValue', { time: formatDate(team.created_at) })" :focusable="false" />
    </div>
  </EntityCard>
</template>