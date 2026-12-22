import { nextTick, reactive, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

let route: { path: string; query: Record<string, string | string[]> }
let router: { push: ReturnType<typeof vi.fn>; replace: ReturnType<typeof vi.fn> }

vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => router,
}))

import { useListQuery } from './useListQuery'

describe('useListQuery', () => {
  beforeEach(() => {
    route = reactive({ path: '/list', query: {} })
    router = { push: vi.fn(), replace: vi.fn() }
  })

  it('从 URL 回填列表状态', () => {
    route.query = { keyword: 'abc', page: '3', page_size: '50', mine_only: '1' }
    const keyword = ref('')
    const page = ref(1)
    const pageSize = ref(20)
    const mineOnly = ref(false)

    useListQuery([
      { key: 'keyword', ref: keyword, defaultValue: '' },
      { key: 'page', ref: page, type: 'number', defaultValue: 1 },
      { key: 'page_size', ref: pageSize, type: 'number', defaultValue: 20 },
      { key: 'mine_only', ref: mineOnly, type: 'boolean', defaultValue: false },
    ])

    expect(keyword.value).toBe('abc')
    expect(page.value).toBe(3)
    expect(pageSize.value).toBe(50)
    expect(mineOnly.value).toBe(true)
  })

  it('同步用户查询时保留无关 query 并省略默认值', () => {
    route.query = { tab: 'overview' }
    const keyword = ref('')
    const page = ref(1)
    const pageSize = ref(20)

    const { sync } = useListQuery([
      { key: 'keyword', ref: keyword, defaultValue: '' },
      { key: 'page', ref: page, type: 'number', defaultValue: 1 },
      { key: 'page_size', ref: pageSize, type: 'number', defaultValue: 20 },
    ])

    keyword.value = 'abc'
    page.value = 2
    sync()

    expect(router.push).toHaveBeenCalledWith({
      path: '/list',
      query: { tab: 'overview', keyword: 'abc', page: '2' },
    })
  })

  it('浏览器前进后退回填状态并触发重拉', async () => {
    const onChange = vi.fn()
    const keyword = ref('')

    useListQuery([{ key: 'keyword', ref: keyword, defaultValue: '' }], { onChange })
    await nextTick()

    route.query = { keyword: 'back' }
    await nextTick()

    expect(keyword.value).toBe('back')
    expect(onChange).toHaveBeenCalledTimes(1)
  })

  it('非法分页参数回退默认值，并只上报变化的键', async () => {
    route.query = { page: '-1', page_size: '1.5' }
    const page = ref(3)
    const pageSize = ref(50)
    const onChange = vi.fn()

    useListQuery(
      [
        { key: 'page', ref: page, type: 'number', defaultValue: 1 },
        { key: 'page_size', ref: pageSize, type: 'number', defaultValue: 20 },
      ],
      { onChange },
    )
    await nextTick()

    expect(page.value).toBe(1)
    expect(pageSize.value).toBe(20)

    route.query = { page: '2' }
    await nextTick()

    expect(onChange).toHaveBeenCalledWith(['page'])
  })

  it('多标签 URL 保留重复参数、去重并支持旧单值与回退', async () => {
    route.query = { tag: ['图论', '入门', '图论'], page: '2' }
    const tags = ref<string[]>([])
    const onChange = vi.fn()
    const { sync } = useListQuery(
      [{ key: 'tag', ref: tags, type: 'string-array', defaultValue: [] }],
      { onChange },
    )
    expect(tags.value).toEqual(['图论', '入门'])
    tags.value = ['DP', '贪心']
    sync()
    expect(router.push).toHaveBeenCalledWith({
      path: '/list',
      query: { tag: ['DP', '贪心'], page: '2' },
    })
    route.query = { tag: ['DP', '贪心'], page: '2' }
    await nextTick()
    expect(onChange).not.toHaveBeenCalled()
    route.query = { tag: '图论' }
    await nextTick()
    expect(tags.value).toEqual(['图论'])
    expect(onChange).toHaveBeenCalledWith(['tag'])
    tags.value = []
    sync()
    expect(router.push).toHaveBeenLastCalledWith({ path: '/list', query: {} })
  })

  it('页面内 sync 不触发 onChange，避免筛选/翻页重复请求', async () => {
    const onChange = vi.fn()
    const keyword = ref('')
    const { sync } = useListQuery([{ key: 'keyword', ref: keyword, defaultValue: '' }], {
      onChange,
    })

    keyword.value = 'abc'
    sync()
    route.query = { keyword: 'abc' }
    await nextTick()

    expect(onChange).not.toHaveBeenCalled()
  })
})
