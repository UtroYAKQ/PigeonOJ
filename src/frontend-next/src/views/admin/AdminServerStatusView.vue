<script setup lang="ts">
/**
 * 服务器状态（/admin/server-status）：宿主机资源、后端进程、依赖健康、判题集群与提交队列。
 * 数据来自后端 15s 采样快照，接口只读内存结果；页面 15s 轮询并在页面隐藏 / 失活时暂停。
 */
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Component } from 'vue'
import { Cpu, Database, Gauge, Loader2, MemoryStick, Server, Timer, Zap } from '@lucide/vue'

import * as adminApi from '@/api/admin'
import EmptyState from '@/components/common/EmptyState.vue'
import PageShell from '@/components/common/PageShell.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import { TONE_SOLID_CLASSES } from '@/components/common/tone'
import { Card } from '@/components/ui/card'
import MetricTile from '@/components/admin/MetricTile.vue'
import SandboxNodeCard from '@/components/admin/SandboxNodeCard.vue'
import { formatDateTime } from '@/utils/format'
import { message } from '@/utils/feedback'
import type { SystemDependency, SystemStatus } from '@/types'

const { t } = useI18n()

const status = ref<SystemStatus | null>(null)
const loading = ref(false)

async function load(options: { silent?: boolean } = {}): Promise<void> {
  if (!options.silent) loading.value = true
  try {
    status.value = await adminApi.adminSystemStatus()
  } catch (error) {
    if (!options.silent) {
      message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    }
  } finally {
    if (!options.silent) loading.value = false
  }
}

// 15s 轮询；页面隐藏时跳过，KeepAlive 失活（切到其他页）时暂停、激活后恢复。
let timer: ReturnType<typeof setInterval> | null = null
let active = false

function stopTimer(): void {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
}

function startTimer(): void {
  stopTimer()
  timer = setInterval(() => {
    if (document.visibilityState === 'visible') void load({ silent: true })
  }, 15000)
}

onMounted(() => {
  active = true
  void load()
  startTimer()
})

onActivated(() => {
  if (!active) {
    active = true
    void load({ silent: true })
  }
  startTimer()
})

onDeactivated(() => {
  active = false
  stopTimer()
})

onBeforeUnmount(() => {
  active = false
  stopTimer()
})

interface DependencyEntry {
  key: string
  label: string
  icon: Component
  data: SystemDependency
}

const dependencies = computed<DependencyEntry[]>(() => {
  const current = status.value
  if (!current) return []
  return [
    {
      key: 'database',
      label: t('admin.serverStatus.database'),
      icon: Database,
      data: current.services.database,
    },
    {
      key: 'redis',
      label: t('admin.serverStatus.redis'),
      icon: Zap,
      data: current.services.redis,
    },
    {
      key: 'minio',
      label: t('admin.serverStatus.minio'),
      icon: Server,
      data: current.services.minio,
    },
  ]
})

const samplerLabel = computed(() => {
  const meta = status.value?.meta
  if (!meta?.sampled_at) return t('admin.serverStatus.waiting')
  return t('admin.serverStatus.lastUpdated', { time: formatDateTime(meta.sampled_at) })
})

const degradedLabel = computed(() => {
  const sources = status.value?.meta.degraded_sources ?? []
  return sources.length ? t('admin.serverStatus.degraded', { sources: sources.join(', ') }) : ''
})

function dependencyTone(data: SystemDependency): 'success' | 'danger' {
  return data.status === 'up' ? 'success' : 'danger'
}

function dependencyLabel(data: SystemDependency): string {
  return data.status === 'up' ? t('admin.serverStatus.up') : t('admin.serverStatus.down')
}

function latencyText(data: SystemDependency): string {
  if (data.latency_ms == null) return t('admin.serverStatus.noLatency')
  return t('admin.serverStatus.latency', { ms: data.latency_ms })
}

function percent(value: number | null): string {
  return value == null ? '—' : `${value.toFixed(0)}%`
}

function clampPercent(value: number | null): number {
  if (value == null) return 0
  return Math.min(100, Math.max(0, value))
}

function barClass(value: number | null): string {
  if (value == null) return TONE_SOLID_CLASSES.default
  if (value > 85) return TONE_SOLID_CLASSES.danger
  if (value > 70) return TONE_SOLID_CLASSES.warning
  return TONE_SOLID_CLASSES.success
}

function formatBytes(bytes: number | null): string {
  if (bytes == null) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let value = bytes
  let index = 0
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024
    index += 1
  }
  return `${value.toFixed(index === 0 || value >= 10 ? 0 : 1)} ${units[index]}`
}

function formatDuration(seconds: number | null): string {
  if (seconds == null) return '—'
  if (seconds < 60) return `${seconds}s`
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  if (days) return `${days}d ${hours}h`
  if (hours) return `${hours}h ${minutes}m`
  return `${minutes}m`
}

function memoryDetail(): string {
  const server = status.value?.server
  if (!server) return '—'
  return t('admin.serverStatus.memoryDetail', {
    used: formatBytes(server.memory_used_bytes),
    total: formatBytes(server.memory_total_bytes),
  })
}

function loadDetail(): string {
  const server = status.value?.server
  if (!server) return '—'
  const value = (number: number | null) => (number == null ? '—' : number.toFixed(2))
  return t('admin.serverStatus.loadDetail', {
    l1: value(server.load_1),
    l5: value(server.load_5),
    l15: value(server.load_15),
  })
}

const containerMemory = computed(() => {
  const process = status.value?.process
  if (!process) return '—'
  if (process.container_memory_bytes == null) return '—'
  if (process.container_memory_limit_bytes == null) {
    return formatBytes(process.container_memory_bytes)
  }
  return t('admin.serverStatus.memoryDetail', {
    used: formatBytes(process.container_memory_bytes),
    total: formatBytes(process.container_memory_limit_bytes),
  })
})
</script>

<template>
  <PageShell
    :title="t('admin.serverStatus.title')"
    :description="t('admin.serverStatus.description')"
  >
    <template #actions>
      <ToneBadge
        :tone="status?.meta.sampler_ok ? 'success' : 'warning'"
        :label="samplerLabel"
        dot
        :pulse="status?.meta.sampler_ok === true"
      />
      <ToneBadge v-if="degradedLabel" tone="warning" :label="degradedLabel" />
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load()" />
    </template>

    <div v-if="loading && !status" class="grid min-h-[240px] place-items-center">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <div
      v-else-if="!status || !status.meta.sampled_at"
      class="grid min-h-[240px] place-items-center"
    >
      <EmptyState :text="t('admin.serverStatus.waiting')" />
    </div>

    <div v-else class="space-y-6">
      <section class="space-y-2.5">
        <h2 class="text-[12px] font-semibold uppercase tracking-wide text-muted-foreground">
          {{ t('admin.serverStatus.dependencies') }}
        </h2>
        <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <Card v-for="dependency in dependencies" :key="dependency.key" class="p-4">
            <header class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2 text-[13px] font-medium">
                <component
                  :is="dependency.icon"
                  class="size-4 text-muted-foreground"
                  :stroke-width="1.8"
                />
                {{ dependency.label }}
              </div>
              <ToneBadge
                :tone="dependencyTone(dependency.data)"
                :label="dependencyLabel(dependency.data)"
                dot
              />
            </header>
            <p class="mt-2 text-[12px] text-muted-foreground">
              {{ latencyText(dependency.data) }}
            </p>
          </Card>
        </div>
      </section>

      <section class="space-y-2.5">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <h2 class="text-[12px] font-semibold uppercase tracking-wide text-muted-foreground">
            {{ t('admin.serverStatus.hostResources') }}
          </h2>
          <p class="text-[11px] text-muted-foreground">{{ t('admin.serverStatus.hostHint') }}</p>
        </div>
        <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <Card class="p-4">
            <header class="flex items-center justify-between text-[12px] text-muted-foreground">
              <span class="flex items-center gap-1.5">
                <Cpu class="size-3.5" :stroke-width="1.8" />
                {{ t('admin.serverStatus.cpu') }}
              </span>
              <span class="tabular-nums">{{ percent(status.server.cpu_percent) }}</span>
            </header>
            <div class="mt-2.5 h-1.5 overflow-hidden rounded-full bg-muted">
              <div
                class="h-full rounded-full transition-[width] duration-300"
                :class="barClass(status.server.cpu_percent)"
                :style="{ width: `${clampPercent(status.server.cpu_percent)}%` }"
              />
            </div>
          </Card>

          <Card class="p-4">
            <header class="flex items-center justify-between text-[12px] text-muted-foreground">
              <span class="flex items-center gap-1.5">
                <MemoryStick class="size-3.5" :stroke-width="1.8" />
                {{ t('admin.serverStatus.memory') }}
              </span>
              <span class="tabular-nums">{{ percent(status.server.memory_percent) }}</span>
            </header>
            <div class="mt-2.5 h-1.5 overflow-hidden rounded-full bg-muted">
              <div
                class="h-full rounded-full transition-[width] duration-300"
                :class="barClass(status.server.memory_percent)"
                :style="{ width: `${clampPercent(status.server.memory_percent)}%` }"
              />
            </div>
            <p class="mt-1.5 text-[11px] text-muted-foreground">{{ memoryDetail() }}</p>
          </Card>

          <Card class="p-4">
            <header class="flex items-center justify-between text-[12px] text-muted-foreground">
              <span class="flex items-center gap-1.5">
                <Gauge class="size-3.5" :stroke-width="1.8" />
                {{ t('admin.serverStatus.load') }}
              </span>
              <span class="tabular-nums">{{
                status.server.load_1 == null ? '—' : status.server.load_1.toFixed(2)
              }}</span>
            </header>
            <p class="mt-2 text-[11px] text-muted-foreground">{{ loadDetail() }}</p>
          </Card>
        </div>
      </section>

      <section class="space-y-2.5">
        <h2 class="text-[12px] font-semibold uppercase tracking-wide text-muted-foreground">
          {{ t('admin.serverStatus.process') }}
        </h2>
        <Card class="p-4">
          <div class="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            <MetricTile
              :label="t('admin.serverStatus.runtime')"
              :value="formatDuration(status.process.uptime_seconds)"
              :icon="Timer"
              :hint="t('admin.serverStatus.pid', { pid: status.process.pid })"
            />
            <MetricTile
              :label="t('admin.serverStatus.version')"
              :value="status.process.version"
            />
            <MetricTile
              :label="t('admin.serverStatus.containerCpu')"
              :value="percent(status.process.container_cpu_percent)"
              :icon="Cpu"
            />
            <MetricTile
              :label="t('admin.serverStatus.containerMemory')"
              :value="containerMemory"
              :icon="MemoryStick"
            />
            <MetricTile
              :label="t('admin.serverStatus.threads')"
              :value="status.process.threads == null ? '—' : String(status.process.threads)"
            />
            <MetricTile
              :label="t('admin.serverStatus.requestsTotal')"
              :value="String(status.requests.total)"
              :hint="t('admin.serverStatus.window', { seconds: status.requests.window_seconds })"
            />
            <MetricTile
              :label="t('admin.serverStatus.requestsError')"
              :value="String(status.requests.server_errors)"
              :icon="Zap"
            />
          </div>
        </Card>
      </section>

      <section class="space-y-2.5">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <h2 class="text-[12px] font-semibold uppercase tracking-wide text-muted-foreground">
            {{ t('admin.serverStatus.judge') }}
          </h2>
          <RouterLink
            to="/admin/sandbox"
            class="text-[12px] font-medium text-brand hover:underline"
          >
            {{ t('admin.serverStatus.viewNodes') }}
          </RouterLink>
        </div>
        <Card class="p-4">
          <div class="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            <MetricTile
              :label="t('admin.serverStatus.nodesOnline')"
              :value="String(status.judge.nodes_online)"
              :icon="Server"
            />
            <MetricTile
              :label="t('admin.serverStatus.capacity')"
              :value="String(status.judge.capacity)"
            />
            <MetricTile
              :label="t('admin.serverStatus.running')"
              :value="String(status.judge.running_tasks)"
            />
            <MetricTile
              :label="t('admin.serverStatus.freeSlots')"
              :value="String(status.judge.free_slots)"
            />
            <MetricTile
              :label="t('admin.serverStatus.pending')"
              :value="String(status.judge.pending)"
            />
            <MetricTile
              :label="t('admin.serverStatus.judging')"
              :value="String(status.judge.judging)"
            />
            <MetricTile
              :label="t('admin.serverStatus.oldestPending')"
              :value="formatDuration(status.judge.oldest_pending_seconds)"
              :icon="Timer"
            />
          </div>
        </Card>

        <div v-if="status.judge.nodes.length" class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <RouterLink
            v-for="node in status.judge.nodes"
            :key="node.id"
            to="/admin/sandbox"
            class="block rounded-lg transition-opacity hover:opacity-90"
          >
            <SandboxNodeCard :node="node" />
          </RouterLink>
        </div>
        <p v-else class="text-[12px] text-muted-foreground">
          {{ t('admin.serverStatus.nodeEmpty') }}
        </p>
      </section>
    </div>
  </PageShell>
</template>