import { createApp, h } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('vue-router', () => ({
  useRoute: () => ({ path: '/admin/problem-sets/s1', params: { id: 's1' }, query: {} }),
  useRouter: () => ({ push: vi.fn() }),
  onBeforeRouteLeave: vi.fn(),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/utils/feedback', () => ({
  message: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
  confirmDialog: vi.fn().mockResolvedValue(true),
}))
vi.mock('@/api/problemSets', () => ({
  getProblemSet: vi.fn(),
  arrangeProblemSetItems: vi.fn(),
  updateProblemSet: vi.fn(),
}))
vi.mock('@/api/orgProblemSets', () => ({
  getOrgProblemSet: vi.fn(),
  arrangeOrgProblemSetItems: vi.fn(),
  searchOrgArrangeableProblems: vi.fn(),
  updateOrgProblemSet: vi.fn(),
}))
vi.mock('@/api/teams', () => ({
  getTeamProblemSet: vi.fn(),
  getTeam: vi.fn(),
  arrangeTeamProblemSetItems: vi.fn(),
  searchTeamArrangeableProblems: vi.fn(),
}))
vi.mock('@/components/common/WorkbenchShell.vue', () => ({
  default: {
    template:
      '<div><slot name="title" /><div class="actions"><slot name="actions" /></div><slot /></div>',
  },
}))
vi.mock('@/components/common/RefreshButton.vue', () => ({
  default: { props: ['loading', 'label'], template: '<button class="refresh">refresh</button>' },
}))
vi.mock('@/components/common/EmptyState.vue', () => ({
  default: { props: ['text'], template: '<div>{{ text }}</div>' },
}))
vi.mock('@/components/common/IconActionButton.vue', () => ({
  default: { props: ['icon', 'label'], template: '<button>{{ label }}</button>' },
}))
vi.mock('@/components/common/MarkdownView.vue', () => ({
  default: { props: ['source'], template: '<div>{{ source }}</div>' },
}))
vi.mock('@/components/common/MarkdownEditor.vue', () => ({
  default: { props: ['modelValue'], template: '<textarea />' },
}))
vi.mock('@/components/common/ToneBadge.vue', () => ({
  default: { props: ['tone', 'label'], template: '<span>{{ label }}</span>' },
}))
vi.mock('@/components/problemsets/ProblemSetVisibilityBadge.vue', () => ({
  default: { props: ['visibility'], template: '<span>{{ visibility }}</span>' },
}))
vi.mock('@/components/problemsets/ProblemPicker.vue', () => ({
  default: {
    props: ['show', 'chosenIds', 'loader'],
    data: () => ({
      picked: {
        id: 'p9',
        title: 'New',
        time_limit_ms: 1000,
        memory_limit_mb: 256,
        status: 'published',
      },
    }),
    template:
      '<div class="picker"><button class="pick-first" @click="$emit(\'add\', picked)">pick</button></div>',
  },
}))
vi.mock('@/components/problemsets/ProblemSetArrangeTable.vue', () => ({
  default: {
    props: [
      'items',
      'total',
      'page',
      'pageSize',
      'offset',
      'loading',
      'disabled',
      'previewable',
      'emptyText',
    ],
    emits: ['move', 'remove', 'reorder', 'preview', 'update:page', 'update:pageSize'],
    template: `
      <div class="arrange-table">
        <span class="draft-ids">{{ items.map((item) => item.problem_id).join(',') }}</span>
        <span class="draft-total">{{ total }}</span>
        <button class="remove-first" @click="$emit('remove', items[0])">remove</button>
        <button class="swap" @click="$emit('reorder', 0, 1)">swap</button>
      </div>
    `,
  },
}))
vi.mock('@/components/ui/button', () => ({
  Button: {
    props: ['disabled', 'variant', 'size'],
    emits: ['click'],
    template:
      '<button :disabled="disabled" @click="$emit(\'click\', $event)"><slot /></button>',
  },
}))
vi.mock('@/components/ui/card', () => ({
  Card: { template: '<div><slot /></div>' },
}))
vi.mock('@/components/ui/dialog', () => ({
  Dialog: { template: '<div><slot /></div>' },
  DialogContent: { template: '<div><slot /></div>' },
  DialogDescription: { template: '<div><slot /></div>' },
  DialogFooter: { template: '<div><slot /></div>' },
  DialogHeader: { template: '<div><slot /></div>' },
  DialogTitle: { template: '<div><slot /></div>' },
}))

import { arrangeProblemSetItems, getProblemSet } from '@/api/problemSets'
import type { ProblemSetDetail } from '@/types'
import AdminProblemSetDetailView from './AdminProblemSetDetailView.vue'

function makeDetail(): ProblemSetDetail {
  return {
    id: 's1',
    title: 'Set',
    visibility: 'public',
    status: 'active',
    owner_id: 'u1',
    item_count: 2,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    items: [
      {
        problem_id: 'p1',
        title: 'P1',
        difficulty: 1,
        time_limit_ms: 1000,
        memory_limit_mb: 256,
        sort_order: 0,
      },
      {
        problem_id: 'p2',
        title: 'P2',
        difficulty: 2,
        time_limit_ms: 1000,
        memory_limit_mb: 256,
        sort_order: 1,
      },
    ],
    item_ids: ['p1', 'p2'],
    items_total: 2,
    solved_count: 0,
    page: 1,
    page_size: 20,
    can_manage: true,
    owner_name: 'admin',
  }
}

async function mountView(): Promise<{ host: HTMLDivElement; app: ReturnType<typeof createApp> }> {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
      render: () => h(TooltipProvider, null, { default: () => h(AdminProblemSetDetailView) }),
    })
  app.mount(host)
  await vi.waitFor(() => expect(host.querySelector('.arrange-table')).not.toBeNull())
  return { host, app }
}

function saveButton(host: HTMLElement): HTMLButtonElement {
  const button = [...host.querySelectorAll('.actions button')].find((node) =>
    node.textContent?.includes('action.save'),
  )
  if (!button) throw new Error('save button not found')
  return button as HTMLButtonElement
}

describe('AdminProblemSetDetailView 编排草稿', () => {
  beforeEach(() => {
    vi.mocked(getProblemSet).mockResolvedValue(makeDetail())
    vi.mocked(arrangeProblemSetItems).mockResolvedValue(null)
  })

  afterEach(() => {
    vi.clearAllMocks()
    document.body.innerHTML = ''
  })

  it('删除只改本地草稿，点击统一保存才提交一次', async () => {
    const { host, app } = await mountView()
    expect(arrangeProblemSetItems).not.toHaveBeenCalled()

    ;(host.querySelector('.remove-first') as HTMLButtonElement).click()
    await Promise.resolve()
    expect(host.querySelector('.draft-ids')?.textContent).toBe('p2')
    expect(host.querySelector('.draft-total')?.textContent).toBe('1')
    expect(arrangeProblemSetItems).not.toHaveBeenCalled()

    saveButton(host).click()
    await vi.waitFor(() => expect(arrangeProblemSetItems).toHaveBeenCalledTimes(1))
    expect(vi.mocked(arrangeProblemSetItems).mock.calls[0][1]).toEqual({
      page: 1,
      page_size: 20,
      removed_problem_ids: ['p1'],
      appended_problem_ids: [],
      ordered_problem_ids: ['p2'],
    })
    expect(getProblemSet).toHaveBeenCalledTimes(2)

    app.unmount()
    host.remove()
  })

  it('添加题目进入草稿，随统一保存一次提交并参与本页顺序', async () => {
    const { host, app } = await mountView()

    ;(host.querySelector('.pick-first') as HTMLButtonElement).click()
    await Promise.resolve()
    expect(host.querySelector('.draft-ids')?.textContent).toBe('p1,p2,p9')
    expect(host.querySelector('.draft-total')?.textContent).toBe('3')
    expect(arrangeProblemSetItems).not.toHaveBeenCalled()

    saveButton(host).click()
    await vi.waitFor(() => expect(arrangeProblemSetItems).toHaveBeenCalledTimes(1))
    expect(vi.mocked(arrangeProblemSetItems).mock.calls[0][1]).toEqual({
      page: 1,
      page_size: 20,
      removed_problem_ids: [],
      appended_problem_ids: ['p9'],
      ordered_problem_ids: ['p1', 'p2', 'p9'],
    })

    app.unmount()
    host.remove()
  })

  it('拖拽重排只改草稿，保存提交当前页最终顺序', async () => {
    const { host, app } = await mountView()

    ;(host.querySelector('.swap') as HTMLButtonElement).click()
    await Promise.resolve()
    expect(host.querySelector('.draft-ids')?.textContent).toBe('p2,p1')
    expect(arrangeProblemSetItems).not.toHaveBeenCalled()

    saveButton(host).click()
    await vi.waitFor(() => expect(arrangeProblemSetItems).toHaveBeenCalledTimes(1))
    expect(vi.mocked(arrangeProblemSetItems).mock.calls[0][1]).toMatchObject({
      removed_problem_ids: [],
      appended_problem_ids: [],
      ordered_problem_ids: ['p2', 'p1'],
    })

    app.unmount()
    host.remove()
  })
})