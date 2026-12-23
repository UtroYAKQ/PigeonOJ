import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { buildCrumbs } from './crumbs'
import { frontRoutes } from './routes/front'
import { userRoutes } from './routes/user'
import {
  virtualContestViewPath,
  virtualProblemContestPath,
  virtualProblemPath,
  virtualProblemSubmissionPath,
} from './virtualContestNavigation'

const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/', children: [...frontRoutes, ...userRoutes] }],
})

// 只测试路由匹配与面包屑，避免加载编辑器及整棵页面依赖树。
for (const record of router.getRoutes()) {
  if (record.components?.default) record.components.default = { render: () => null }
}

describe('virtual contest problem navigation', () => {
  it.each([
    ['/contests/c', 'contest-virtual-problem', 'contest-problem'],
    ['/teams/t/contests/c', 'team-contest-virtual-problem', 'team-contest-problem'],
    ['/user/contests/public/c', 'user-public-contest-virtual-problem', 'user-public-contest-problem'],
    ['/user/contests/team/t/c', 'user-team-contest-virtual-problem', 'user-team-contest-problem'],
  ])('keeps the contest context for the editor, standalone evaluation and records list in %s', async (base, name, formal) => {
    const path = virtualProblemPath(base, 'session-1', 'p')
    await router.push(path)
    const editor = router.currentRoute.value
    expect(editor.name).toBe(name)
    expect(editor.params).toMatchObject({ cid: 'c', virtualId: 'session-1', problemId: 'p' })
    expect(editor.meta).toMatchObject({ requiresAuth: true, contextPage: true, hidden: true })
    expect(router.resolve(base + '/problems/p').name).toBe(formal)
    const parent = buildCrumbs(editor, (key) => key).find((crumb) => crumb.label === 'contests.detail.title')
    const contestPath = virtualProblemContestPath(editor.path)
    expect(contestPath).toBe(base)
    expect(parent?.to).toBe(virtualContestViewPath(contestPath, 'session-1', 'problems'))
    const submissionPath = virtualProblemSubmissionPath(editor.path, 'record-1')
    await router.push(submissionPath)
    const submission = router.currentRoute.value
    expect(submission.name).toBe(`${name}-submission`)
    expect(submission.meta).toMatchObject({ requiresAuth: true, contextPage: true })
    expect(submission.params).toMatchObject({ cid: 'c', virtualId: 'session-1', problemId: 'p', id: 'record-1' })
    const crumbs = buildCrumbs(submission, (key) => key)
    expect(crumbs.find((crumb) => crumb.label === 'problems.detail.title')?.to).toBe(editor.path)
    expect(crumbs.find((crumb) => crumb.label === 'contests.detail.title')?.to).toBe(parent?.to)
    const judged = router.resolve(virtualContestViewPath(contestPath, 'session-1', 'submissions', 'record-1'))
    expect(judged.path).toBe(base)
    expect(judged.query).toEqual({ virtual: 'session-1', view: 'submissions', record: 'record-1' })
  })
})
