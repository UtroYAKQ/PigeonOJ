import type { RouteLocationNormalizedLoaded, RouteRecordRaw } from 'vue-router'

import { virtualContestViewPath, virtualProblemContestPath } from '../virtualContestNavigation'

export interface ProblemCrumb {
  titleKey: string
  path: string | ((route: RouteLocationNormalizedLoaded) => string)
}

export interface ProblemContextDef {
  /** 题目分组节点相对父路由的 path（含参数），如 ':setId/problems/:problemId' */
  groupPath: string
  /** 写题页路由 name（默认子路由 ''），保持既有命名以免断链 */
  problemName: string
  /** 评测结果路由 name，保持既有命名以免断链 */
  submissionName: string
  /** 题解相关路由 name 前缀（生成 `${prefix}-solutions` / `-solution-new` 等） */
  solutionPrefix: string
  /** 题目详情绝对路径（参数取自当前路由），供面包屑 / 跳转复用 */
  problemRoutePath: (route: RouteLocationNormalizedLoaded) => string
  /** 题目详情之上（到上下文详情为止）的面包屑父链 */
  contextParents: ProblemCrumb[]
  /** 比赛上下文题解门禁：比赛结束前经路由守卫处理（仅题解子路由） */
  contestGate?: boolean
}

/**
 * 生成某个「题目上下文」下的一整棵子树：
 *
 *   分组节点 groupPath（无 title / 无组件，仅作路由层级，不进面包屑）
 *     ├─ ''（写题页 ProblemDetailView）
 *     ├─ submissions/:id（评测结果）
 *     └─ solutions / solutions/new / solutions/:solutionId / solutions/:solutionId/edit
 *
 * 这样评测、题解成为写题页的真实子路由，不再在每个上下文里各手写一套；
 * 面包屑仍用 contextParents 显式声明（分组节点无 title，不会重复）。
 */
export function buildProblemContextRoutes(def: ProblemContextDef): RouteRecordRaw {
  const problemDetailParent: ProblemCrumb = {
    titleKey: 'problems.detail.title',
    path: def.problemRoutePath,
  }
  const solutionsPath = (route: RouteLocationNormalizedLoaded) =>
    `${def.problemRoutePath(route)}/solutions`
  const solutionParents: ProblemCrumb[] = [
    ...def.contextParents,
    problemDetailParent,
    { titleKey: 'problems.solutions.title', path: solutionsPath },
  ]
  const contestGate = def.contestGate ?? false

  return {
    path: def.groupPath,
    children: [
      {
        path: '',
        name: def.problemName,
        component: () => import('@/views/problems/ProblemDetailView.vue'),
        meta: {
          title: '题目详情',
          titleKey: 'problems.detail.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: def.contextParents,
        },
      },
      {
        path: 'submissions/:id',
        name: def.submissionName,
        component: () => import('@/views/problems/SubmissionView.vue'),
        meta: {
          title: '评测结果',
          titleKey: 'problems.submission.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: [...def.contextParents, problemDetailParent],
        },
      },
      {
        path: 'solutions',
        name: `${def.solutionPrefix}-solutions`,
        component: () => import('@/views/community/ProblemSolutionsView.vue'),
        meta: {
          title: '题解',
          titleKey: 'problems.solutions.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          contestGate,
          breadcrumbParent: [...def.contextParents, problemDetailParent],
        },
      },
      {
        path: 'solutions/new',
        name: `${def.solutionPrefix}-solution-new`,
        component: () => import('@/views/community/SolutionEditorView.vue'),
        meta: {
          title: '写题解',
          titleKey: 'problems.solutions.createTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          contestGate,
          breadcrumbParent: solutionParents,
        },
      },
      {
        path: 'solutions/:solutionId',
        name: `${def.solutionPrefix}-solution-detail`,
        component: () => import('@/views/community/SolutionDetailView.vue'),
        meta: {
          title: '题解详情',
          titleKey: 'problems.solutions.detailTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          contestGate,
          breadcrumbParent: solutionParents,
        },
      },
      {
        path: 'solutions/:solutionId/edit',
        name: `${def.solutionPrefix}-solution-edit`,
        component: () => import('@/views/community/SolutionEditorView.vue'),
        meta: {
          title: '编辑题解',
          titleKey: 'problems.solutions.editTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          contestGate,
          breadcrumbParent: solutionParents,
        },
      },
    ],
  }
}

/** Use the normal editor/result page layout with virtual-session-only endpoints. */
export function buildVirtualProblemRoute(
  contestPath: string,
  name: string,
  parents: ProblemCrumb[] = [],
): RouteRecordRaw {
  const problemRoute = (route: RouteLocationNormalizedLoaded) =>
    route.path.replace(/\/submissions\/[^/]+\/?$/, '')
  const problemParents: ProblemCrumb[] = [
    ...parents,
    {
      titleKey: 'contests.detail.title',
      path: (route) =>
        virtualContestViewPath(virtualProblemContestPath(problemRoute(route)), String(route.params.virtualId), 'problems'),
    },
  ]
  const pageMeta = { requiresAuth: true, hidden: true, contextPage: true }
  return {
    path: `${contestPath}/virtual/:virtualId/problems/:problemId`,
    children: [
      {
        path: '',
        name,
        component: () => import('@/views/contests/VirtualProblemView.vue'),
        meta: {
          ...pageMeta,
          titleKey: 'problems.detail.title',
          breadcrumbParent: problemParents,
        },
      },
      {
        path: 'submissions/:id',
        name: `${name}-submission`,
        component: () => import('@/views/contests/VirtualSubmissionView.vue'),
        meta: {
          ...pageMeta,
          titleKey: 'problems.submission.title',
          breadcrumbParent: [...problemParents, { titleKey: 'problems.detail.title', path: problemRoute }],
        },
      },
    ],
  }
}
