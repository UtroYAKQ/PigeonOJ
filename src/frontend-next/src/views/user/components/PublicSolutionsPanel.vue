<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { profileSolutionPath } from '@/router/contextNavigation'
import { useI18n } from 'vue-i18n'

import { listUserPublicSolutions } from '@/api/users'
import SolutionShareList from '@/components/community/SolutionShareList.vue'
import type { SolutionSummary } from '@/types'

const props = withDefaults(
  defineProps<{
    userId: string
    emptyTextKey?: string
  }>(),
  { emptyTextKey: 'userProfile.noSolutions' },
)

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const pageSize = 20
const items = ref<SolutionSummary[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(false)

async function load(): Promise<void> {
  if (!props.userId) return
  loading.value = true
  try {
    const result = await listUserPublicSolutions(props.userId, page.value, pageSize)
    items.value = result.items
    total.value = result.total
  } finally {
    loading.value = false
  }
}

function onPageChange(p: number): void {
  if (p === page.value) return
  page.value = p
  void load()
}

function openSolution(item: SolutionSummary): void {
  void router.push(profileSolutionPath(route, item.problem_id, item.id))
}

onMounted(load)
watch(() => props.userId, () => {
  page.value = 1
  void load()
})
</script>

<template>
  <div class="flex min-h-[320px] flex-1 flex-col gap-3">
    <SolutionShareList
      :solutions="items"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :empty-text="t(props.emptyTextKey)"
      hide-scrollbar
      @open="openSolution"
      @update:page="onPageChange"
    />
  </div>
</template>
