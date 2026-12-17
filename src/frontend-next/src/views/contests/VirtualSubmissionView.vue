<script setup lang="ts">
import { watch } from 'vue'
import { useRoute } from 'vue-router'

import { virtualApi } from '@/api/virtual'
import SubmissionResultPage from '@/components/submission/SubmissionResultPage.vue'
import { useSubmissionPolling } from '@/composables/useSubmissionPolling'

const route = useRoute()
const { submission, loading, pollingStopped, refreshNow } = useSubmissionPolling(() => {
  const { cid, virtualId, id } = route.params
  return virtualApi(String(cid), String(virtualId)).result(String(id))
})

watch(
  [() => route.params.cid, () => route.params.virtualId, () => route.params.id],
  ([cid, virtualId, id]) => {
    if (typeof cid !== 'string' || typeof virtualId !== 'string' || typeof id !== 'string') return
    // A reused personal-center route must not show the previous submission while fetching.
    submission.value = null
    refreshNow()
  },
  { immediate: true },
)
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
