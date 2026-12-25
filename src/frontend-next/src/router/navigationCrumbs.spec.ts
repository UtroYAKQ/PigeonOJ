import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createI18n } from 'vue-i18n'
import zh from '@/i18n/locales/zh-CN'
import en from '@/i18n/locales/en-US'
import { adminRoutes } from './routes/admin'
import { frontRoutes } from './routes/front'
import { userRoutes } from './routes/user'
import { publicRoutes } from './routes/public'
import { buildNavigationCrumbs, navigationEntityKey } from './navigationCrumbs'

const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/', children: [...frontRoutes, ...adminRoutes, ...userRoutes] },
    ...publicRoutes,
  ],
})
const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh, 'en-US': en } })
const names: Record<string, string> = {
  '/problems/p': '两数之和',
  '/problem-sets/s': '图论基础',
  '/problem-sets/s/problems/p': '最短路',
  '/contests/c': 'JXNU新年娱乐赛',
  '/contests/c/problems/p': '算法组和新年的故事',
  '/contests/c/virtual/v/problems/p': 'A. 算法组和新年的故事',
  '/teams/t': '算法组',
  '/teams/t/homeworks/h': '第三周作业',
  '/teams/t/homeworks/h/problems/p': '最短路',
  '/orgs/o': '算法协会',
  '/orgs/o/sets/s': '图论训练',
  '/user/wrong-book/p': '两数之和',
  '/user/contests/public/c': 'JXNU新年娱乐赛',
  '/admin/problems/p': '两数之和',
  '/admin/contests/c': 'JXNU新年娱乐赛',
  '/plaza/a': '我的算法学习笔记',
}
const get = (path: string) =>
  buildNavigationCrumbs(router.resolve(path), i18n.global.t, (key) => names[key])
describe('semantic navigation breadcrumb', () => {
  it.each([
    ['/', []],
    ['/problems/list', ['题库']],
    ['/problems/p', ['题库', '两数之和']],
    ['/problems/p/submissions/s', ['题库', '两数之和', '评测结果']],
    ['/problem-sets/s/problems/p', ['题单', '图论基础', '最短路']],
    ['/contests/c', ['比赛', 'JXNU新年娱乐赛']],
    ['/contests/c/problems/p', ['比赛', 'JXNU新年娱乐赛', '算法组和新年的故事']],
    [
      '/contests/c/virtual/v/problems/p',
      ['比赛', 'JXNU新年娱乐赛 · 虚拟参赛', 'A. 算法组和新年的故事'],
    ],
    ['/teams/t/homeworks/h/problems/p', ['团队', '算法组', '第三周作业', '最短路']],
    ['/orgs/o/sets/s', ['组织', '算法协会', '图论训练']],
    ['/user/wrong-book/p', ['个人中心', '错题本', '两数之和']],
    [
      '/user/contests/public/c/submissions/s',
      ['个人中心', '比赛记录', 'JXNU新年娱乐赛', '评测结果'],
    ],
    ['/admin/problems/p/edit/cases', ['题目管理', '两数之和', '样例与测试点']],
    ['/admin/contests/c/edit/problems', ['比赛管理', 'JXNU新年娱乐赛', '编排题目']],
    ['/plaza/a/edit', ['广场', '我的算法学习笔记', '编辑分享']],
  ])('%s', (path, labels) => {
    expect(get(path).map((item) => item.label)).toEqual(labels)
  })
  it('preserves real return destinations, including the virtual session and tab', () => {
    expect(get('/contests/c/problems/p')[1].to).toBe('/contests/c?tab=problems')
    expect(get('/contests/c/submissions/s')[1].to).toBe('/contests/c?tab=submissions')
    expect(get('/contests/c/virtual/v/problems/p')[1].to).toBe(
      '/contests/c?virtual=v&view=problems',
    )
    expect(get('/teams/t/homeworks/h/problems/p')[1].to).toBe('/teams/t?tab=homework')
    expect(
      get('/admin/contests/c/edit/problems/p/preview').some(
        (item) => item.to === '/admin/contests/c/tools?tab=problems',
      ),
    ).toBe(true)
    expect(
      get('/admin/contests/c/edit/problems/p/preview?from=wizard').some(
        (item) => item.to === '/admin/contests/c/edit/problems',
      ),
    ).toBe(true)
    expect(get('/user/contests/public/c/submissions/s')[2].to).toBe(
      '/user/contests/public/c?tab=submissions',
    )
  })
  it('uses a neutral localized fallback, not a raw ID, on independent direct entry', () => {
    const items = get('/problems/private-uuid')
    expect(items.map((x) => x.label)).toEqual(['题库', '当前题目'])
    expect(items.at(-1)?.to).toBeUndefined()
    expect(navigationEntityKey(router.resolve('/contests/c/submissions/s'))).toBeUndefined()
    expect(navigationEntityKey(router.resolve('/problems/p/submissions/s'))).toBeUndefined()
    expect(navigationEntityKey(router.resolve('/problems/p'))).toBe('/problems/p')
  })
  it('never invents a problem/post for a related user route', () => {
    expect(get('/problems/users/user123').map((x) => x.label)).toEqual(['题库', '用户主页'])
    expect(get('/plaza/users/user123').map((x) => x.label)).toEqual(['广场', '用户主页'])
  })
  it('has a non-link final item and real resolvable ancestors for every named route in both languages', () => {
    for (const locale of ['zh-CN', 'en-US'] as const) {
      i18n.global.locale.value = locale
      for (const route of router.getRoutes().filter((r) => r.name && !r.meta.public)) {
        const path = route.path.replace(/:\w+/g, 'example')
        const items = get(path)
        if (path === '/') continue
        expect(items.length, path).toBeGreaterThan(0)
        expect(items.at(-1)?.to, path).toBeUndefined()
        for (const item of items) {
          expect(item.label, path).not.toContain('example')
          expect(item.label, path).not.toMatch(/^(?:nav|breadcrumb|problems|contests|teams|user)\./)
          if (item.to) expect(router.resolve(item.to).name, item.to).toBeDefined()
        }
      }
    }
    i18n.global.locale.value = 'zh-CN'
  })
})
