<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { CalendarRange, Ellipsis, ListChecks, Loader2, Users } from '@lucide/vue'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import ContestCountdown from '@/components/contests/ContestCountdown.vue'
import ContestStatusBadge from '@/components/contests/ContestStatusBadge.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { formatDateTime } from '@/utils/format'
import type { ContestDetail } from '@/types'

defineProps<{
  detail: ContestDetail
  now: number
  registering?: boolean
  canViewRealBoard?: boolean
}>()

const emit = defineEmits<{
  register: []
  edit: []
  tools: []
  viewRealBoard: []
}>()

const { t } = useI18n()
</script>

<template>
  <Card class="shrink-0 border-border/60 px-4 py-4 md:px-5">
    <div class="flex flex-wrap items-start gap-4">
      <BaseAvatar
        kind="contest"
        :src="detail.logo"
        :name="detail.title"
        :size="56"
        :round="false"
        :radius="0"
        bordered
      />

      <div class="min-w-0 flex-1 space-y-1.5">
        <div class="flex flex-wrap items-center gap-2">
          <h1 class="min-w-0 truncate text-[22px] font-semibold leading-tight tracking-tight">
            {{ detail.title }}
          </h1>
          <ContestStatusBadge :status="detail.status" />

          <ToneBadge tone="default" :label="detail.rule_type" />
          <ToneBadge
            v-if="detail.my_registration === 'registered'"
            tone="success"
            :label="t('contests.detail.registered')"
          />
          <ToneBadge
            v-if="detail.board_frozen"
            tone="warning"
            :label="t('contests.boardFrozenTag')"
          />
        </div>

        <div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12.5px] text-muted-foreground">
          <span class="inline-flex items-center gap-1.5">
            <ListChecks class="size-3.5" />
            {{ t('contests.detail.problems') }}
            <strong class="font-semibold tabular-nums text-foreground">{{
              detail.problem_count
            }}</strong>
          </span>
          <span class="inline-flex items-center gap-1.5">
            <Users class="size-3.5" />
            {{ t('contests.detail.registeredCount') }}
            <strong class="font-semibold tabular-nums text-foreground">{{
              detail.registered_count
            }}</strong>
          </span>
          <span class="inline-flex items-center gap-1.5 tabular-nums">
            <CalendarRange class="size-3.5" />
            {{ formatDateTime(detail.start_time) }} → {{ formatDateTime(detail.end_time) }}
          </span>
        </div>
      </div>

      <div class="flex shrink-0 flex-wrap items-center gap-3">
        <ContestCountdown
          :start-time="detail.start_time"
          :end-time="detail.end_time"
          :status="detail.status"
          :now="now"
        />
        <Button
          v-if="detail.can_register"
          size="sm"
          :disabled="registering"
          @click="emit('register')"
        >
          <Loader2 v-if="registering" class="size-4 animate-spin" />
          {{ t('contests.detail.register') }}
        </Button>
        <DropdownMenu v-if="detail.can_manage">
          <DropdownMenuTrigger as-child>
            <Button variant="ghost" size="icon-sm" :aria-label="t('teams.detail.more')">
              <Ellipsis class="size-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" class="w-44">
            <DropdownMenuItem :disabled="detail.status !== 'scheduled'" @select="emit('edit')">
              {{ t('contests.detail.manage') }}
            </DropdownMenuItem>
            <DropdownMenuItem @select="emit('tools')">
              {{ t('contests.tools.title') }}
            </DropdownMenuItem>
            <DropdownMenuItem v-if="canViewRealBoard" @select="emit('viewRealBoard')">
              {{ t('contests.tools.realBoard') }}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  </Card>
</template>
