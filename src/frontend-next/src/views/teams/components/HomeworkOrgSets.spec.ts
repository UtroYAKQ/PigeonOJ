import { createApp, h, ref, type App } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import { getOrg } from '@/api/orgs'
import { listOrgProblemSets } from '@/api/orgProblemSets'
import type { ProblemSetSummary } from '@/types'
import HomeworkOrgSets from './HomeworkOrgSets.vue'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string, params?: { name?: string }) => params?.name ?? key }) }))
vi.mock('@/api/http', () => ({ ApiError: class extends Error {} }))
vi.mock('@/api/orgs', () => ({ getOrg: vi.fn() }))
vi.mock('@/api/orgProblemSets', () => ({ listOrgProblemSets: vi.fn() }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isAdmin: false }) }))
vi.mock('@/components/common/OverflowText.vue', () => ({
  default: { props: ['text'], template: '<span>{{ text }}</span>' },
}))
vi.mock('@/components/common/SearchFilterBar.vue', () => ({
  default: { template: '<div><slot name="actions" /></div>' },
}))
vi.mock('@/components/common/PaginatedTable.vue', () => ({
  default: {
    props: ['data', 'rowClick', 'page'],
    template: '<div><button v-for="row in data" :key="row.id" @click="rowClick(row)">{{ row.title }}</button><button class="next" @click="$emit(\'update:page\', 2)">next</button><slot name="pager-left" /></div>',
  },
}))

let app: App | null = null
let host: HTMLElement | null = null
afterEach(() => { app?.unmount(); host?.remove(); app = null; host = null; vi.resetAllMocks() })
const item = (id: string, title: string, item_count: number) => ({ id, title, item_count }) as ProblemSetSummary

it('retains the chosen organization set across pages and displays its selection status', async () => {
  const first = item('a', 'Selected set', 2)
  const empty = item('b', 'Empty set', 0)
  const later = item('c', 'Other set', 1)
  vi.mocked(getOrg).mockResolvedValue({ my_role: 'admin' } as Awaited<ReturnType<typeof getOrg>>)
  vi.mocked(listOrgProblemSets)
    .mockResolvedValueOnce({ items: [first, empty], total: 3, page: 1, page_size: 10 })
    .mockResolvedValueOnce({ items: [later], total: 3, page: 2, page_size: 10 })
  const model = ref<ProblemSetSummary | null>(null)
  host = document.createElement('div')
  document.body.append(host)
  app = createApp({ render: () => h(HomeworkOrgSets, { orgId: 'org', orgName: 'Organization', modelValue: model.value, 'onUpdate:modelValue': (value) => { model.value = value } }) })
  app.mount(host)
  const click = (text: string) => [...host!.querySelectorAll('button')].find(button => button.textContent === text)!.click()
  await vi.waitFor(() => expect(host!.textContent).toContain(first.title))
  click(first.title)
  expect(model.value?.id).toBe('a')
  click(empty.title)
  expect(model.value?.id).toBe('a')
  click('next')
  await vi.waitFor(() => expect(host!.textContent).toContain(later.title))
  expect(model.value?.id).toBe('a')
  expect([...host.querySelectorAll('[role="status"]')].some(node => node.textContent === first.title)).toBe(true)
  expect(vi.mocked(listOrgProblemSets)).toHaveBeenLastCalledWith('org', expect.objectContaining({ page: 2 }))
})
