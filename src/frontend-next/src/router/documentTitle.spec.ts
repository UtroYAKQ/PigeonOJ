import { describe, expect, it } from 'vitest'
import type { RouteLocationNormalizedLoaded } from 'vue-router'
import {
  applyRouteDocumentTitle,
  registerDocumentTitleResolver,
  resolveEntityDocumentTitle,
} from './documentTitle'

function route(path: string, titleKey = 'problems.detail.title'): RouteLocationNormalizedLoaded {
  return { path, fullPath: path, params: {}, query: {}, meta: { titleKey }, matched: [] } as unknown as RouteLocationNormalizedLoaded
}

describe('authorized entity browser titles', () => {
  it('uses current names, not retained ancestor names or action page names', () => {
    const titles = new Map([
      ['/contests/c', 'Contest title'],
      ['/contests/c/problems/p', 'A. Problem title'],
      ['/problem-sets/s', 'Set title'],
    ])
    expect(resolveEntityDocumentTitle(route('/contests/c'), titles)).toBe('Contest title')
    expect(resolveEntityDocumentTitle(route('/contests/c/problems/p'), titles)).toBe('A. Problem title')
    expect(resolveEntityDocumentTitle(route('/problem-sets/s'), titles)).toBe('Set title')
    expect(resolveEntityDocumentTitle(route('/contests/c/problems/other'), titles)).toBeUndefined()
    expect(resolveEntityDocumentTitle(route('/contests/c/problems/p/submissions/x'), titles)).toBeUndefined()
    expect(resolveEntityDocumentTitle(route('/problems/list'), titles)).toBeUndefined()
  })

  it('reacts to updated site name and language without replacing authorized names', () => {
    const p = route('/problems/p')
    const titles = new Map<string,string>()
    const done = registerDocumentTitleResolver((r) => resolveEntityDocumentTitle(r, titles))
    try {
      applyRouteDocumentTitle(p, 'PigeonOJ', () => '题目详情')
      expect(document.title).toBe('题目详情 · PigeonOJ')
      titles.set('/problems/p', '订单满减结算')
      applyRouteDocumentTitle(p, 'PigeonOJ', () => 'Problem detail')
      expect(document.title).toBe('订单满减结算 · PigeonOJ')
      applyRouteDocumentTitle(p, 'Demo', () => 'Problem detail')
      expect(document.title).toBe('订单满减结算 · Demo')
      titles.clear()
      applyRouteDocumentTitle(p, 'Demo', () => 'Problem detail')
      expect(document.title).toBe('Problem detail · Demo')
    } finally {
      done()
    }
  })

  it('cleans up only the owning layout resolver', () => {
    const first = registerDocumentTitleResolver(() => 'old')
    const second = registerDocumentTitleResolver(() => 'new')
    try {
      first()
      applyRouteDocumentTitle(route('/problems/p'), 'OJ', () => 'generic')
      expect(document.title).toBe('new · OJ')
    } finally {
      second()
    }
    applyRouteDocumentTitle(route('/problems/p'), 'OJ', () => 'generic')
    expect(document.title).toBe('generic · OJ')
  })
})
