import { createApp } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@lucide/vue', () => ({
  Cpu: { template: '<span />' },
  Database: { template: '<span />' },
  Gauge: { template: '<span />' },
  Loader2: { template: '<span />' },
  MemoryStick: { template: '<span />' },
  Server: { template: '<span />' },
  Timer: { template: '<span />' },
  Zap: { template: '<span />' },
}))
vi.mock('@/utils/format', () => ({ formatDateTime: () => 'time' }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/api/admin', () => ({ adminSystemStatus: vi.fn() }))
vi.mock('@/components/common/PageShell.vue', () => ({
  default: { template: '<div><slot name="actions" /><slot /></div>' },
}))
vi.mock('@/components/common/RefreshButton.vue', () => ({
  default: { template: '<button />' },
}))
vi.mock('@/components/common/ToneBadge.vue', () => ({
  default: { props: ['label'], template: '<span>{{ label }}</span>' },
}))
vi.mock('@/components/common/EmptyState.vue', () => ({
  default: { props: ['text'], template: '<div>{{ text }}</div>' },
}))
vi.mock('@/components/admin/SandboxNodeCard.vue', () => ({
  default: { template: '<div class="node-card" />' },
}))
vi.mock('@/components/ui/card', () => ({
  Card: { template: '<div><slot /></div>' },
}))

import { adminSystemStatus } from '@/api/admin'
import AdminServerStatusView from './AdminServerStatusView.vue'
import type { SystemStatus } from '@/types'

const snapshot: SystemStatus = {
  server: {
    cpu_percent: 13,
    memory_used_bytes: 1024 * 1024 * 512,
    memory_total_bytes: 1024 * 1024 * 1024,
    memory_percent: 50,
    load_1: 0.42,
    load_5: 0.38,
    load_15: 0.31,
  },
  process: {
    pid: 1234,
    version: '0.1.0',
    uptime_seconds: 3661,
    container_cpu_percent: 8,
    container_memory_bytes: 1024 * 1024 * 256,
    container_memory_limit_bytes: 1024 * 1024 * 512,
    rss_bytes: 1024 * 1024 * 128,
    threads: 17,
  },
  services: {
    database: { status: 'up', latency_ms: 1.2 },
    redis: { status: 'up', latency_ms: 0.6 },
    minio: { status: 'down', latency_ms: null },
  },
  judge: {
    nodes_online: 1,
    capacity: 8,
    running_tasks: 3,
    free_slots: 5,
    pending: 2,
    judging: 1,
    oldest_pending_seconds: 65,
    nodes: [
      {
        id: 'n1',
        name: 'node-1',
        status: 'online',
        load: 0.25,
        cpu_usage: 10,
        memory_usage: 20,
        running_tasks: 2,
        last_heartbeat_at: '2026-12-04T12:00:00Z',
        version: '0.1.0',
      },
    ],
  },
  requests: { window_seconds: 300, total: 42, server_errors: 1 },
  meta: {
    sampled_at: '2026-12-04T12:00:00Z',
    sampler_ok: true,
    environment: 'production',
    app_version: '0.1.0',
    degraded_sources: ['minio'],
  },
}

describe('AdminServerStatusView', () => {
  beforeEach(() => {
    vi.mocked(adminSystemStatus).mockResolvedValue(snapshot)
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('渲染依赖健康、资源与判题队列，并复用节点卡片', async () => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp(AdminServerStatusView)
    app.component('RouterLink', { template: '<a><slot /></a>' })
    app.mount(host)

    await vi.waitFor(() =>
      expect(host.textContent).toContain('admin.serverStatus.dependencies'),
    )
    expect(host.textContent).toContain('admin.serverStatus.judge')
    expect(host.textContent).toContain('admin.serverStatus.pending')
    expect(host.textContent).toContain('13%')
    expect(host.textContent).toContain('42')
    expect(host.textContent).toContain('1m')
    expect(host.querySelector('.node-card')).toBeTruthy()

    app.unmount()
    host.remove()
  })
})