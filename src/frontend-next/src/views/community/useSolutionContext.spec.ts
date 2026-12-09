import { describe, expect, it, vi } from 'vitest'

let route: { path: string; params: Record<string, string> }

vi.mock('vue-router', () => ({
  useRoute: () => route,
}))

import { useSolutionContext } from './useSolutionContext'

describe('useSolutionContext', () => {
  it('缺少题号时返回空串，不得生成字面量 undefined', () => {
    route = { path: '/problems/list', params: {} }
    const { problemId } = useSolutionContext()
    expect(problemId.value).toBe('')
  })

  it('缓存页离开题目上下文后不再把 undefined 拼进 API 路径', () => {
    route = { path: '/problems/list', params: {} }
    const { solutionsBase } = useSolutionContext()
    expect(solutionsBase.value).not.toContain('undefined')
  })

  it('题目上下文正常取到 problemId', () => {
    route = { path: '/problems/abc/solutions', params: { problemId: 'abc' } }
    const { problemId } = useSolutionContext()
    expect(problemId.value).toBe('abc')
  })
})