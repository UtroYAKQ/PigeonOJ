<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { virtualContestViewPath, virtualProblemContestPath } from '@/router/virtualContestNavigation'
import ProblemDetailView from '@/views/problems/ProblemDetailView.vue'

const route = useRoute()
const router = useRouter()
const attempt = computed(() => ({
  cid: String(route.params.cid),
  sid: String(route.params.virtualId),
  pid: String(route.params.problemId),
}))

function openRecords(record?: string): void {
  // Keep the existing virtual contest's records tab and embedded evaluation result.
  void router.push(
    virtualContestViewPath(virtualProblemContestPath(route.path), attempt.value.sid, 'submissions', record),
  )
}
</script>

<template>
  <ProblemDetailView :key="route.path" :attempt="attempt" @records="openRecords" />
</template>
