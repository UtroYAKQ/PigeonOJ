<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2, MessageCircle } from '@lucide/vue'

import { listUserPublicSolutions } from '@/api/users'
import EmptyState from '@/components/common/EmptyState.vue'
import { Button } from '@/components/ui/button'
import { formatDate } from '@/utils/format'
import type { SolutionSummary } from '@/types'

const props = withDefaults(defineProps<{ userId: string; emptyTextKey?: string }>(), { emptyTextKey: 'userProfile.noSolutions' })

const { t } = useI18n()

const PAGE_SIZE = 20
const items = ref<SolutionSummary[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(false)
const loaded = ref(false)
const hasMore = computed(() => items.value.length < total.value)

async function load(nextPage: number): Promise<void> {
  if (!props.userId) return
  loading.value = true
  try {
    const result = await listUserPublicSolutions(props.userId, nextPage, PAGE_SIZE)
    items.value = nextPage === 1 ? result.items : [...items.value, ...result.items]
    total.value = result.total
    page.value = nextPage
    loaded.value = true
  } finally {
    loading.value = false
  }
}

function reload(): Promise<void> {
  items.value = []
  total.value = 0
  loaded.value = false
  return load(1)
}

onMounted(reload)
watch(() => props.userId, reload)
</script>

<template>
  <div class="flex min-h-full flex-col">
    <div v-if="loading && !loaded" class="flex flex-1 items-center justify-center">
      <Loader2 class="size-5 animate-spin text-muted-foreground" />
    </div>
    <div v-else-if="loaded && items.length === 0" class="flex flex-1 items-center justify-center">
      <EmptyState :text="t(props.emptyTextKey)" />
    </div>
    <div v-else class="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(270px,1fr))]">
      <RouterLink
        v-for="item in items"
        :key="item.id"
        :to="`/problems/${item.problem_id}/solutions/${item.id}`"
        class="flex flex-col gap-2 rounded-xl border bg-card p-4 transition-colors hover:bg-accent/40"
      >
        <p class="truncate text-sm font-medium">{{ item.title }}</p>
        <p class="line-clamp-2 text-xs text-muted-foreground">{{ item.excerpt || '—' }}</p>
        <div
          class="mt-auto flex items-center justify-between pt-1 text-[11px] text-muted-foreground"
        >
          <span>{{ formatDate(item.created_at) }}</span>
          <span class="inline-flex items-center gap-1">
            <MessageCircle class="size-3.5" :stroke-width="1.8" />
            {{ item.comment_count }}
          </span>
        </div>
      </RouterLink>
    </div>

    <div v-if="hasMore" class="mt-4 flex justify-center">
      <Button variant="outline" size="sm" :disabled="loading" @click="load(page + 1)">
        <Loader2 v-if="loading" class="size-3.5 animate-spin" />
        {{ t('userProfile.loadMore') }}
      </Button>
    </div>
  </div>
</template>
