<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { postPath } from '@/router/contextNavigation'
import { useI18n } from 'vue-i18n'

import { listUserPublicPlazaPosts } from '@/api/users'
import PaginatedCardGrid from '@/components/common/PaginatedCardGrid.vue'
import { formatDate } from '@/utils/format'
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
      <RouterLink
        :to="postPath(route, (item as PlazaPostSummary).id)"
        class="flex min-h-[136px] flex-col gap-2 rounded-xl border bg-card p-4 transition-colors hover:bg-accent/40"
      >
        <p class="text-sm font-medium"><OverflowText :text="(item as PlazaPostSummary).title" :focusable="false" /></p>
        <p class="text-xs text-muted-foreground"><OverflowText :text="(item as PlazaPostSummary).description_excerpt || '—'" :lines="2" :focusable="false" /></p>
        <div class="mt-auto flex items-center justify-between pt-1 text-[11px] text-muted-foreground">
          <span>{{ formatDate((item as PlazaPostSummary).created_at) }}</span>
        </div>
      </RouterLink>
    </template>
  </PaginatedCardGrid>
</template>
