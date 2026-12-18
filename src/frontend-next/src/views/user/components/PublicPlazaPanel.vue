<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { postPath } from '@/router/contextNavigation'
import { useI18n } from 'vue-i18n'

import { listUserPublicPlazaPosts } from '@/api/users'
import PaginatedCardGrid from '@/components/common/PaginatedCardGrid.vue'
import PlazaPostCard from '@/components/community/PlazaPostCard.vue'
import type { PlazaPostSummary } from '@/types'

const props = withDefaults(
  defineProps<{
    userId: string
    emptyTextKey?: string
  }>(),
  { emptyTextKey: 'userProfile.noPosts' },
)

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const pageSize = 20
const items = ref<PlazaPostSummary[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(false)

async function load(): Promise<void> {
  if (!props.userId) return
  loading.value = true
  try {
    const result = await listUserPublicPlazaPosts(props.userId, page.value, pageSize)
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

function openPost(item: PlazaPostSummary): void {
  void router.push(postPath(route, item.id))
}

onMounted(load)
watch(() => props.userId, () => {
  page.value = 1
  void load()
})
</script>

<template>
  <PaginatedCardGrid
    :items="items"
    :loading="loading"
    :total="total"
    :page="page"
    :page-size="pageSize"
    :empty-text="t(props.emptyTextKey)"
    hide-scrollbar
    @update:page="onPageChange"
  >
    <template #default="{ item }">
      <PlazaPostCard :share="item" @open="openPost" />
    </template>
  </PaginatedCardGrid>
</template>
