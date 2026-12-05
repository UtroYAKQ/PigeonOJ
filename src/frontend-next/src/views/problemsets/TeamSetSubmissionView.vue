<script setup lang="ts">
import { onMounted } from 'vue'
import { useRoute } from 'vue-router'

import { getTeamProblemSetSubmission } from '@/api/teams'
import SubmissionResultPage from '@/components/submission/SubmissionResultPage.vue'
import { useSubmissionPolling } from '@/composables/useSubmissionPolling'

const route = useRoute()

const teamId = String(route.params.teamId)
const setId = String(route.params.setId)

const { submission, loading, pollingStopped, load, refreshNow } = useSubmissionPolling(() =>
  getTeamProblemSetSubmission(teamId, setId, String(route.params.sid)),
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