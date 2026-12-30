import { createApp, h, nextTick, type App } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ProblemPicker from './ProblemPicker.vue'

vi.mock('vue-i18n', async (importOriginal) => ({ ...(await importOriginal<typeof import('vue-i18n')>()), useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/problems', () => ({ listProblems: vi.fn() }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isAdmin: false }) }))
vi.mock('@/components/ui/dialog', () => ({
  Dialog: { template: '<div><slot /></div>' },
  DialogContent: { template: '<div><slot /></div>' },
  DialogTitle: { template: '<div><slot /></div>' },
  DialogDescription: { template: '<div><slot /></div>' },
}))
vi.mock('@/components/common/PaginatedTable.vue', () => ({
  default: {
    props: ['data', 'page', 'total', 'columns'],
    template: '<div><span class="rows">{{ data.map(row => row.title).join(",") }}</span><button class="page" @click="$emit(\'update:page\', 2)">{{ page }}</button></div>',
  },
}))
vi.mock('@/components/common/SearchFilterBar.vue', () => ({
  default: { template: '<div><slot /><slot name="actions" /></div>' },
}))

let app: App | null = null
let host: HTMLElement | null = null
afterEach(() => { app?.unmount(); host?.remove(); app = null; host = null })

const response = (title: string) => ({ items: [{ id: title, title }], total: 40, page: 1, page_size: 20 })
async function mountPicker(loader: ReturnType<typeof vi.fn>, organizationFilter: boolean) {
  host = document.createElement('div')
  document.body.append(host)
  app = createApp({ render: () => h(ProblemPicker, { show: true, loader, organizationFilter, chosenIds: new Set(['saved']) }) })
  app.mount(host)
  await nextTick()
  await Promise.resolve()
  return host
}

describe('organization-only team problem selector', () => {
  it('defaults to the combined list, resets page on toggle and ignores an older response', async () => {
    let resolveOld!: (data: ReturnType<typeof response>) => void
    const loader = vi.fn()
      .mockResolvedValueOnce(response('combined'))
      .mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve }))
      .mockResolvedValueOnce(response('organization'))
      .mockResolvedValueOnce(response('combined again'))
    const root = await mountPicker(loader, true)
    expect(loader.mock.calls[0]?.[0]).not.toHaveProperty('org_only')
    root.querySelector<HTMLButtonElement>('.page')!.click()
    await nextTick()
    expect(loader.mock.calls[1]?.[0].page).toBe(2)
    const checkbox = root.querySelector<HTMLElement>('[role="checkbox"]')!
    checkbox.click()
    await vi.waitFor(() => expect(root.querySelector('.rows')?.textContent).toBe('organization'))
    expect(loader.mock.calls[2]?.[0]).toMatchObject({ page: 1, org_only: true })
    resolveOld(response('old page'))
    await Promise.resolve()
    await nextTick()
    expect(root.querySelector('.rows')?.textContent).toBe('organization')
    checkbox.click()
    await vi.waitFor(() => expect(root.querySelector('.rows')?.textContent).toBe('combined again'))
    expect(loader.mock.calls[3]?.[0]).not.toHaveProperty('org_only')
  })
  it('does not expose this filter for ordinary selectors or unaffiliated teams', async () => {
    const root = await mountPicker(vi.fn().mockResolvedValue(response('combined')), false)
    expect(root.querySelector('[role="checkbox"]')).toBeNull()
  })
})
