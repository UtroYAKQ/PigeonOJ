<script setup lang="ts">
import { onMounted } from 'vue'
import { useRoute } from 'vue-router'

import { homeworkApi } from '@/api/homework'
import SubmissionResultPage from '@/components/submission/SubmissionResultPage.vue'
import { useSubmissionPolling } from '@/composables/useSubmissionPolling'

const route = useRoute()
const teamId = String(route.params.teamId)
const homeworkId = String(route.params.homeworkId)

const { submission, loading, pollingStopped, load, refreshNow } = useSubmissionPolling(() =>
  homeworkApi(teamId, homeworkId).submission(String(route.params.sid)),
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
