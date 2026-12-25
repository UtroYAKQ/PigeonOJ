<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
/**
 * 后台真实榜单页（公开赛 /admin/contests/:cid/board，团队赛 /teams/:teamId/contests/:cid/board）。
 * 管理角色专用：以 submissions 为事实源展示真实榜（含封榜期成绩），不跳前台比赛详情。
 */
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import ContestManagementSkeleton from './contest-components/ContestManagementSkeleton.vue'
import { ArrowLeft } from '@lucide/vue'

import { contextRoot } from '@/router/contextNavigation'
import { getContest } from '@/api/contests'
import { getTeamContest } from '@/api/teams'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import { Button } from '@/components/ui/button'
import { message } from '@/utils/feedback'
import StandingsPanel from '@/views/contests/components/StandingsPanel.vue'
import type { ContestDetail } from '@/types'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const contestId = String(route.params.cid ?? route.params.id ?? '')
const teamId = route.params.teamId ? String(route.params.teamId) : null
const detail = ref<ContestDetail | null>(null)
useNavigationCrumbTitle(() => detail.value?.title)
const loading = ref(true)

const contextBase = computed(() => contextRoot(route))
const toolsPath = computed(() => `${contextBase.value}/tools`)

async function load(): Promise<void> {
  loading.value = true
  try {
    detail.value = await (teamId ? getTeamContest(teamId, contestId) : getContest(contestId))
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <WorkbenchShell>
    <template #title>
      <div class="flex min-w-0 items-center gap-2">
        <span class="shrink-0 text-[15px] font-semibold">
          {{ t('contests.tools.realBoard') }}
        </span>
        <OverflowText
          v-if="detail"
          :text="`· ${detail.title}`"
          class="min-w-0 text-[13px] text-muted-foreground"
        />
      </div>
    </template>
    <template #actions>
      <Button variant="outline" size="sm" class="gap-1.5" @click="router.push(toolsPath)">
        <ArrowLeft class="size-3.5" />
        {{ t('contests.tools.backToTools') }}
      </Button>
    </template>

    <div v-if="detail" class="flex min-h-0 flex-1 flex-col">
      <StandingsPanel
        :detail="detail"
        :team-id="teamId"
        :context-base="contextBase"
        :active="true"
        :refresh-token="0"
        force-reveal
        :show-me="false"
      />
    </div>
    <ContestManagementSkeleton v-else-if="loading" variant="board" />
    <div v-else class="grid flex-1 place-items-center">
      <span class="text-[13px] text-muted-foreground">{{ t('common.loadFailed') }}</span>
    </div>
  </WorkbenchShell>
</template>