<script setup lang="ts">
/**
 * 比赛提交详情（上下文路由 /contests/:cid/submissions/:sid，团队路由同构）：
 * 经比赛统一入口端点读取（报名选手赛中仅查看本人，赛后按比赛权限开放），不跳出比赛上下文。
 */
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'

import { getContestSubmission } from '@/api/contests'
import { getTeamContestSubmission } from '@/api/teams'
import SubmissionResultPage from '@/components/submission/SubmissionResultPage.vue'
import { useSubmissionPolling } from '@/composables/useSubmissionPolling'

const route = useRoute()

const contestId = computed(() => String(route.params.cid))
const teamId = computed(() => (route.params.teamId ? String(route.params.teamId) : null))

const { submission, loading, pollingStopped, load, refreshNow } = useSubmissionPolling(() =>
  teamId.value
    ? getTeamContestSubmission(teamId.value, contestId.value, String(route.params.sid))
    : getContestSubmission(contestId.value, String(route.params.sid)),
)

onMounted(() => {
  void load()
})
</script>

<template>
  <SubmissionResultPage
    :submission="submission"
    :loading="loading"
    :polling-stopped="pollingStopped"
    :refreshing="loading"
    @refresh="refreshNow"
  />
</template>
