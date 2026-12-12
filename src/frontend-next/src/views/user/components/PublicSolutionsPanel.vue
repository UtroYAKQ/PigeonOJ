<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2, MessageCircle } from '@lucide/vue'

import { listUserPublicSolutions } from '@/api/users'
import EmptyState from '@/components/common/EmptyState.vue'
import Pager from '@/components/common/Pager.vue'
import { formatDate } from '@/utils/format'
import type { SolutionSummary } from '@/types'

const props = withDefaults(
  defineProps<{
    userId: string
    emptyTextKey?: string
    linkBase?: string
  }>(),
  { emptyTextKey: 'userProfile.noSolutions', linkBase: '' },
)

const { t } = useI18n()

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

function to(item: SolutionSummary): string {
  return props.linkBase ? `${props.linkBase}/${item.id}` : `/problems/${item.problem_id}/solutions/${item.id}`
}

onMounted(load)
watch(() => props.userId, () => { page.value = 1; void load() })
</script>

<template>
  <div class="flex min-h-full flex-col">
    <div v-if="loading && !items.length" class="flex flex-1 items-center justify-center">
      <Loader2 class="size-5 animate-spin text-muted-foreground" />
    </div>
    <div v-else-if="!items.length" class="flex flex-1 items-center justify-center">
      <EmptyState :text="t(props.emptyTextKey)" />
    </div>
    <div v-else class="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(270px,1fr))]">
      <RouterLink
        v-for="item in items"
        :key="item.id"
        :to="to(item)"
        class="flex flex-col gap-2 rounded-xl border bg-card p-4 transition-colors hover:bg-accent/40"
      >
        <p class="truncate text-sm font-medium">{{ item.title }}</p>
        <p class="line-clamp-2 text-xs text-muted-foreground">{{ item.excerpt || '—' }}</p>
        <div class="mt-auto flex items-center justify-between pt-1 text-[11px] text-muted-foreground">
          <span>{{ formatDate(item.created_at) }}</span>
          <span class="inline-flex items-center gap-1">
            <MessageCircle class="size-3.5" :stroke-width="1.8" />
            {{ item.comment_count }}
          </span>
        </div>
      </RouterLink>
    </div>

    <div v-if="total > pageSize" class="mt-4">
      <Pager :page="page" :page-size="pageSize" :total="total" @update:page="onPageChange" />
    </div>
  </div>
</template>
