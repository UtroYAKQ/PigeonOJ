<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { previewTeamArrangeableProblem } from '@/api/teams'
import { getOrgProblem } from '@/api/orgs'
import { getProblem } from '@/api/problems'
import ErrorState from '@/components/common/ErrorState.vue'
import PageShell from '@/components/common/PageShell.vue'
import ProblemMetaBar from '@/components/problem/ProblemMetaBar.vue'
import ProblemStatement from '@/components/problem/ProblemStatement.vue'
import { message } from '@/utils/feedback'
import type { ProblemDetail } from '@/types'

const route = useRoute()
const { t } = useI18n()

const problem = ref<ProblemDetail | null>(null)
useNavigationCrumbTitle(() => problem.value?.title)
const loading = ref(false)
const teamPreview = computed(() => route.name === 'team-contest-arrange-preview')

const problemId = computed(() => String(route.params.problemId ?? route.params.id))
const orgId = computed(() => {
  const raw = route.params.orgId ?? route.query.org
  return raw ? String(raw) : null
})
/** 题目归属作用域：预设题单内混合组织题 / 全站题，由来源按 ?scope= 指定 */
const scope = computed<'org' | 'global'>(() => {
  const raw = route.query.scope
  if (raw === 'org' || raw === 'global') return raw
  return orgId.value ? 'org' : 'global'
})

async function load(): Promise<void> {
  loading.value = true
  try {
    if (teamPreview.value) {
      problem.value = await previewTeamArrangeableProblem(String(route.params.teamId), problemId.value, String(route.params.cid))
      return
    }
    problem.value =
      scope.value === 'org' && orgId.value
        ? await getOrgProblem(orgId.value, problemId.value)
        : await getProblem(problemId.value)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('problems.detail.loadFailed'))
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <PageShell
    :title="t('problems.preview.title')"
    :description="t('problems.preview.description')"
    :fill="loading || !problem"
  >
    <div v-if="loading" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <section v-else-if="problem">
      <ProblemMetaBar :problem="problem" show-title :show-visibility="!teamPreview" :show-authoring-status="!teamPreview" :show-reverify-tag="!teamPreview" />
      <div class="my-5 h-px bg-border" role="separator" />
      <ProblemStatement :problem="problem" />
    </section>

    <div v-else class="list-empty">
      <ErrorState :message="t('problems.detail.loadFailed')" />
    </div>
  </PageShell>
</template>
