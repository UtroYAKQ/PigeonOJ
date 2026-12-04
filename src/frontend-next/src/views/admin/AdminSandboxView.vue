<script setup lang="ts">
/**
 * 沙箱节点状态（/admin/sandbox）：读 Redis 热数据展示在线节点负载 / CPU / 内存 / 运行任务。
 * 刷新按钮手动拉取；节点卡片抽到 components/admin/SandboxNodeCard.vue 与服务器状态页共用。
 */
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import * as adminApi from '@/api/admin'
import EmptyState from '@/components/common/EmptyState.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import SandboxNodeCard from '@/components/admin/SandboxNodeCard.vue'
import { message } from '@/utils/feedback'
import type { SandboxNode } from '@/types'

const { t } = useI18n()

const nodes = ref<SandboxNode[]>([])
const loading = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    nodes.value = await adminApi.adminSandboxStatus()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    loading.value = false
  }
}

onMounted(load)

const onlineNodes = computed(() => nodes.value.filter((node) => node.status === 'online'))
const avgLoad = computed(() =>
  onlineNodes.value.length
    ? onlineNodes.value.reduce((sum, node) => sum + node.load, 0) / onlineNodes.value.length
    : 0,
)
</script>

<template>
  <WorkbenchShell :title="t('admin.sandbox.title')">
    <template #actions>
      <ToneBadge
        tone="success"
        :label="t('admin.sandbox.online', { online: onlineNodes.length, total: nodes.length })"
      />
      <ToneBadge
        tone="info"
        :label="t('admin.sandbox.avgLoad', { load: (avgLoad * 100).toFixed(0) })"
      />
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
    </template>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div v-if="loading && !nodes.length" class="grid min-h-[240px] place-items-center">
        <Loader2 class="size-6 animate-spin text-muted-foreground" />
      </div>

      <div v-else-if="nodes.length" class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        <SandboxNodeCard v-for="node in nodes" :key="node.id" :node="node" />
      </div>

      <div v-else class="grid h-full min-h-[240px] place-items-center">
        <EmptyState :text="t('admin.sandbox.empty')" />
      </div>
    </div>
  </WorkbenchShell>
</template>