import type { RouteLocationNormalizedLoaded } from 'vue-router'
import { describe, expect, it } from 'vitest'

import { buildCrumbs } from './crumbs'

function fakeRoute(
  matched: Array<{ path: string; meta?: Record<string, unknown> }>,
  params: Record<string, string>,
): RouteLocationNormalizedLoaded {
  return { matched, params } as unknown as RouteLocationNormalizedLoaded
}

describe('buildCrumbs', () => {
  it('代码编辑面包屑的详情项链接到解析后的详情路径', () => {
    const route = fakeRoute(
      [
        { path: '/plaza', meta: { titleKey: 'nav.plaza' } },
        { path: ':id', meta: {} },
        {
          path: 'edit',
          meta: {
            titleKey: 'plaza.editTitle',
            breadcrumbParent: [
              {
                titleKey: 'plaza.detailTitle',
                path: (current: RouteLocationNormalizedLoaded) =>
                  `/plaza/${current.params.id}`,
              },
              { titleKey: 'nav.plaza', path: '/plaza' },
            ],
          },
        },
      ],
      { id: 'share-123' },
    )

    expect(buildCrumbs(route, (key) => key)).toEqual([
      { label: 'nav.plaza', to: '/plaza' },
      { label: 'plaza.detailTitle', to: '/plaza/share-123' },
      { label: 'plaza.editTitle', to: undefined },
    ])
  })

  it('比赛题目面包屑不出现公共比赛列表，返回比赛详情保留题目 tab', () => {
    const route = fakeRoute(
      [
        { path: '/contests', meta: { titleKey: 'nav.contests', breadcrumbSkip: true } },
        {
          path: '/contests/:cid/problems/:problemId',
          meta: {
            titleKey: 'problems.detail.title',
            breadcrumbParent: {
              titleKey: 'contests.detail.title',
              path: (current: RouteLocationNormalizedLoaded) =>
                `/contests/${current.params.cid}?tab=problems`,
            },
          },
        },
      ],
      { cid: 'c1', problemId: 'p1' },
    )

    expect(buildCrumbs(route, (key) => key)).toEqual([
      { label: 'contests.detail.title', to: '/contests/c1?tab=problems' },
      { label: 'problems.detail.title', to: undefined },
    ])
  })
})