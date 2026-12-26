<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Ellipsis, Loader2 } from '@lucide/vue'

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
import type { ContestDetail } from '@/types'

defineProps<{
  detail: ContestDetail
  now: number
  virtual?: boolean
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
    <div class="flex flex-wrap items-start gap-3 sm:gap-4">
      <BaseAvatar
        kind="contest"
        :src="detail.logo"
        :name="detail.title"
        :size="56"
        :round="false"
        :radius="0"
        bordered
        class="shrink-0"
      />

      <div class="min-w-0 flex-1 space-y-2">
        <div class="flex items-center gap-1">
          <h1 class="min-w-0 break-words text-[18px] font-semibold leading-snug tracking-tight sm:text-[22px] sm:leading-tight">
            {{ detail.title }}
          </h1>
          <slot name="share" />
        </div>

        <div class="flex flex-wrap items-center gap-1.5 sm:gap-2">
          <ToneBadge v-if="virtual" tone="primary" :label="t('contests.virtual.badge')" />
          <ContestStatusBadge :status="detail.status" plain />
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

      </div>

      <div class="flex w-full shrink-0 flex-wrap items-center justify-between gap-2 empty:hidden sm:w-auto sm:justify-start sm:gap-3">
        <slot />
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
          {{ t(virtual?'contests.virtual.join':'contests.detail.register') }}
        </Button>
        <Button
          v-if="!virtual && detail.my_registration === 'registered' && detail.identifier_prompt != null && now < Date.parse(detail.start_time)"
          variant="outline" size="sm" :disabled="registering" @click="emit('register')"
        >{{ t('contests.identifier.edit') }}</Button>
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
