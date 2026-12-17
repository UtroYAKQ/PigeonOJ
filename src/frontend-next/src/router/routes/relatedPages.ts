import type { RouteMeta, RouteRecordRaw } from 'vue-router'
import { contextRoot } from '../contextNavigation'

// 根路径只声明一次。越具体的上下文优先，例如团队赛优先于团队。
export const frontContexts = {
  '/teams/:teamId/contests/:cid': 'contests.detail.title',
  '/teams/:teamId/homeworks/:homeworkId': 'teams.hw.title',
  '/teams/:teamId/sets/:setId': 'problemSets.detail.title',
  '/teams/:teamId': 'teams.detail.title',
  '/orgs/:orgId/sets/:setId': 'problemSets.detail.title',
  '/orgs/:orgId': 'orgs.detail.title',
  '/problem-sets/:setId': 'problemSets.detail.title',
  '/contests/:cid': 'contests.detail.title',
  '/problems': 'nav.problems',
  '/plaza': 'nav.plaza',
}

export const userContexts = {
  '/user/contests/public/:cid': 'contests.detail.title',
  '/user/contests/team/:teamId/:cid': 'contests.detail.title',
  '/user': 'user.home',
}

export const adminContexts = {
  '/admin/submissions': 'nav.submissionsManage',
  '/admin/problems': 'nav.problemsManage',
  '/admin/problem-sets': 'nav.problemSetsManage',
  '/admin/contests/:cid': 'contests.tools.title',
  '/admin/contests': 'nav.contestsManage',
  '/admin/virtual-sessions': 'nav.virtualManage',
  '/admin/homeworks': 'nav.homeworksManage',
  '/admin/teams': 'nav.teamsManage',
  '/admin/orgs': 'nav.orgsManage',
  '/admin/solutions': 'nav.solutionsManage',
  '/admin/plaza': 'nav.plazaManage',
  '/admin/users': 'nav.users',
  '/admin/online': 'nav.onlineUsers',
  '/admin/reports': 'nav.reports',
  '/admin/logs': 'nav.logs',
}

function relatedPages(root: string, titleKey: string, parent: string): RouteRecordRaw[] {
  const admin = parent === '/admin'
  const prefix = root.slice(parent.length + 1)
  const contestGate = !admin && root.includes(':cid')
  const team = root.includes(':teamId')
  const shared: RouteMeta = {
    hidden: true,
    contextPage: true,
    requiresAuth: admin || parent === '/inbox' || parent === '/user' || team || root.startsWith('/orgs/'),
    breadcrumbParent: {
      titleKey,
      path:
        root === '/admin/contests/:cid' ? (route) => `${contextRoot(route)}/tools` : contextRoot,
    },
  }
  const pages: RouteRecordRaw[] = []
  function add(
    path: string,
    titleKey: string,
    component: NonNullable<RouteRecordRaw['component']>,
    meta: RouteMeta = {},
  ) {
    pages.push({
      path: prefix ? `${prefix}/${path}` : path,
      name: `related:${root}/${path}`,
      component,
      meta: { ...shared, titleKey, ...meta },
    })
  }

  if (root !== '/admin/users') {
    add('users/:id', 'userProfile.title', () => import('@/views/user/UserPublicView.vue'))
  }
  if (root === '/user') return pages // 个人中心已有题解与帖子子路由
  if (admin) {
    if (root !== '/admin/solutions') {
      add(
        'solutions/:id',
        'admin.solutions.detailTitle',
        () => import('@/views/admin/AdminSolutionDetailView.vue'),
      )
    }
    if (root !== '/admin/plaza') {
      add(
        'plaza/:id',
        'admin.plaza.detailTitle',
        () => import('@/views/admin/AdminPlazaPostDetailView.vue'),
      )
    }
    return pages
  }
  if (root !== '/problems') {
    const meta = { contestGate, requiresAuth: true }
    add(
      'solutions/:solutionId',
      'problems.solutions.detailTitle',
      () => import('@/views/community/SolutionDetailView.vue'),
      meta,
    )
    if (!team) {
      add(
        'solutions/:solutionId/edit',
        'problems.solutions.editTitle',
        () => import('@/views/community/SolutionEditorView.vue'),
        meta,
      )
    }
  }
  if (root !== '/plaza') {
    add('posts/:id', 'plaza.detailTitle', () => import('@/views/community/PlazaPostDetailView.vue'))
    add(
      'posts/:id/edit',
      'plaza.editTitle',
      () => import('@/views/community/PlazaPostEditorView.vue'),
      { requiresAuth: true },
    )
  }
  return pages
}

/** 在声明阶段绑定导航归属，兼容详情 :id 和深层 :cid / :teamId 等不同参数名。 */
export function withRelatedPages(
  records: RouteRecordRaw[],
  contexts: Record<string, string>,
  parent: '' | '/admin' | '/user' | '/inbox' = '',
): RouteRecordRaw[] {
  const shape = (path: string) => path.replace(/:\w+/g, ':')
  const roots = Object.keys(contexts)
    .map((root) => ({ root, pattern: shape(root) }))
    .sort((a, b) => b.pattern.length - a.pattern.length)
  const pages = Object.entries(contexts).flatMap(([root, title]) =>
    relatedPages(root, title, parent),
  )

  function bind(record: RouteRecordRaw, base: string) {
    const path = record.path ? `${base}/${record.path}` : base
    const pattern = shape(path)
    const context = roots.find(
      (item) => pattern === item.pattern || pattern.startsWith(item.pattern + '/'),
    )?.root
    if (context) {
      const activeMenu = context
        .split('/')
        .slice(0, parent === '/admin' ? 3 : 2)
        .join('/')
      record.meta = { context, activeMenu, ...record.meta }
    }
    record.children?.forEach((child) => bind(child, path))
  }
  const routes = [...records, ...pages]
  routes.forEach((record) => bind(record, parent))
  return routes
}
