import { createApp, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'

const routerMocks = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), params: { id: 'p1' } as Record<string, string> }))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: routerMocks.params }),
  useRouter: () => routerMocks,
}))
vi.mock('@/api/problems', () => ({
  createProblem: vi.fn(),
  getProblem: vi.fn(),
  listActiveTags: vi.fn(),
  updateProblem: vi.fn(),
}))
vi.mock('@/api/orgs', () => ({ createOrgProblem: vi.fn(), getOrgProblem: vi.fn() }))
vi.mock('@/utils/feedback', () => ({
  message: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}))
vi.mock('@/components/common/MarkdownEditor.vue', () => ({
  default: {
    props: ['modelValue', 'minHeight', 'fixedHeight', 'compact', 'enableHtml'],
    emits: ['update:modelValue'],
    template:
      '<textarea class="markdown-stub" :data-fixed-height="fixedHeight" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
}))
vi.mock('@/views/problems/components/CollapsibleEditor.vue', () => ({
  default: {
    props: [
      'modelValue',
      'title',
      'addLabel',
      'hideLabel',
      'defaultOpen',
      'minHeight',
      'fixedHeight',
      'compact',
      'enableHtml',
    ],
    template:
      '<div class="collapsible-stub" :data-title="title" :data-fixed-height="fixedHeight" :data-default-open="String(defaultOpen)" />',
  },
}))
vi.mock('@/views/problems/components/StatementMetaGrid.vue', () => ({
  default: {
    props: [
      'tags',
      'visibility',
      'timeLimit',
      'memoryLimit',
      'difficulty',
      'visibilityOptions',
      'showVisibility',
      'tagOptions',
    ],
    template: '<div class="metadata-stub" :data-visibility="visibility" :data-show-visibility="String(showVisibility)" />',
  },
}))

import { createProblem, getProblem, listActiveTags, updateProblem } from '@/api/problems'
import { createOrgProblem } from '@/api/orgs'
import type { ProblemDetail } from '@/types'
import ProblemStatementView from './ProblemStatementView.vue'

const loaded = {
  id: 'p1',
  title: 'Old title',
  background: 'Background',
  description: 'Description',
  input_description: 'Input',
  output_description: 'Output',
  note: null,
  solution: null,
  owner_id: 'u1',
  tags: [{ id: 't1', name: 'DP' }],
  visibility: 'public',
  time_limit_ms: 1000,
  memory_limit_mb: 256,
  difficulty: 1200,
  samples: [],
  can_manage: true,
} as unknown as ProblemDetail

function saveButton(host: HTMLElement): HTMLButtonElement {
  return Array.from(host.querySelectorAll('button')).find((button) =>
    button.textContent?.includes('problems.wizard.saveExit'),
  )!
}

function collapsibleStub(host: HTMLElement, title: string): HTMLElement | null {
  return host.querySelector(`.collapsible-stub[data-title="${title}"]`)
}

function populateNewProblem(host: HTMLElement): void {
  const title = host.querySelector<HTMLInputElement>('#problem-title')!
  title.value = 'New problem'
  title.dispatchEvent(new Event('input'))
  for (const field of host.querySelectorAll<HTMLTextAreaElement>('.markdown-stub')) {
    field.value = 'Required content'
    field.dispatchEvent(new Event('input'))
  }
}

describe('ProblemStatementView', () => {
  it('defaults a new global problem to private and saves that visibility', async () => {
    routerMocks.params = {}
    vi.mocked(listActiveTags).mockResolvedValue([])
    vi.mocked(createProblem).mockResolvedValue({ id: 'p2' } as Awaited<ReturnType<typeof createProblem>>)
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp(ProblemStatementView)
    app.mount(host)
    try {
      expect(host.querySelector<HTMLElement>('.metadata-stub')?.dataset.visibility).toBe('private')
      populateNewProblem(host)
      await nextTick()
      saveButton(host).click()
      await vi.waitFor(() => expect(createProblem).toHaveBeenCalledWith(
        expect.objectContaining({ title: 'New problem', visibility: 'private' }),
      ))
    } finally {
      app.unmount()
      host.remove()
      routerMocks.params = { id: 'p1' }
    }
  })

  it('keeps organisation problem visibility server-controlled', async () => {
    routerMocks.params = { orgId: 'org1' }
    vi.mocked(listActiveTags).mockResolvedValue([])
    vi.mocked(createOrgProblem).mockResolvedValue({ id: 'p3' } as Awaited<ReturnType<typeof createOrgProblem>>)
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp(ProblemStatementView)
    app.mount(host)
    try {
      await vi.waitFor(() => expect(host.querySelector<HTMLElement>('.metadata-stub')?.dataset.visibility).toBe('org_visible'))
      expect(host.querySelector<HTMLElement>('.metadata-stub')?.dataset.showVisibility).toBe('false')
      populateNewProblem(host)
      await nextTick()
      saveButton(host).click()
      await vi.waitFor(() => expect(createOrgProblem).toHaveBeenCalledWith(
        'org1',
        expect.objectContaining({ title: 'New problem', visibility: undefined }),
      ))
    } finally {
      app.unmount()
      host.remove()
      routerMocks.params = { id: 'p1' }
    }
  })
  it('centers loading state, skips unchanged saves, and submits only changed fields', async () => {
    let release!: (problem: ProblemDetail) => void
    vi.mocked(getProblem).mockReturnValue(
      new Promise<ProblemDetail>((resolve) => {
        release = resolve
      }),
    )
    vi.mocked(listActiveTags).mockResolvedValue([])
    vi.mocked(updateProblem).mockResolvedValue({} as never)
    routerMocks.push.mockReset()
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp(ProblemStatementView)
    app.mount(host)
    try {
      await vi.waitFor(() => expect(host.querySelector('[role="status"]')).not.toBeNull())
      const status = host.querySelector('[role="status"]')
      expect(status?.classList.contains('list-empty')).toBe(true)
      expect(host.firstElementChild?.classList.contains('min-h-full')).toBe(true)

      release(loaded)
      await vi.waitFor(() => expect(host.querySelector('#problem-title')).not.toBeNull())
      expect(host.querySelector('[role="status"]')).toBeNull()
      expect(host.querySelector<HTMLElement>('.metadata-stub')?.dataset.visibility).toBe('public')
      expect(collapsibleStub(host, 'problems.create.solution')?.dataset.defaultOpen).toBe('false')
      expect([...host.querySelectorAll<HTMLElement>('.markdown-stub')].map((el) => el.dataset.fixedHeight))
        .toEqual(['220px', '420px', '220px', '220px'])
      expect(collapsibleStub(host, 'problems.create.note')?.dataset.fixedHeight).toBe('200px')
      expect(collapsibleStub(host, 'problems.create.solution')?.dataset.fixedHeight).toBe('260px')

      expect(saveButton(host).dataset.variant).toBe('outline')
      saveButton(host).click()
      await vi.waitFor(() => expect(routerMocks.push).toHaveBeenCalledWith('/admin/problems'))
      expect(updateProblem).not.toHaveBeenCalled()

      routerMocks.push.mockClear()
      const title = host.querySelector<HTMLInputElement>('#problem-title')!
      title.value = 'New title'
      title.dispatchEvent(new Event('input'))
      await vi.waitFor(() => expect(saveButton(host).disabled).toBe(false))
      saveButton(host).click()
      await vi.waitFor(() =>
        expect(updateProblem).toHaveBeenCalledWith('p1', { title: 'New title' }),
      )
    } finally {
      app.unmount()
      host.remove()
    }
  })

  it('opens the official solution section by default when a solution exists', async () => {
    vi.mocked(getProblem).mockResolvedValue({ ...loaded, solution: 'Editorial body' })
    vi.mocked(listActiveTags).mockResolvedValue([])
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp(ProblemStatementView)
    app.mount(host)
    try {
      await vi.waitFor(() =>
        expect(collapsibleStub(host, 'problems.create.solution')?.dataset.defaultOpen).toBe('true'),
      )
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
