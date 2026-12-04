import type { RouteRecordRaw } from 'vue-router'

import { buildProblemContextRoutes } from './problemContextRoutes'

/**
 * 个人中心路由（hidden：不在前台侧栏显示；入口在头像菜单）。
 * 仿 /admin：父路由仅作分组容器（无组件），个人主页 / 资料 / 安全 / 会话为其子页；
 * 进入 /user 区后 AppLayout 把侧栏切换为「个人中心」独立导航。
 */
export const userRoutes: RouteRecordRaw[] = [
  {
    path: 'user',
    meta: {
      requiresAuth: true,
      hidden: true,
    },
    children: [
      {
        path: '',
        name: 'user-home',
        component: () => import('@/views/user/UserHomeView.vue'),
        meta: {
          title: '个人主页',
          titleKey: 'user.home',
          icon: 'Home',
          requiresAuth: true,
        },
      },
      {
        path: 'profile',
        name: 'user-profile',
        component: () => import('@/views/user/ProfileView.vue'),
        meta: {
          title: '个人资料',
          titleKey: 'user.profile',
          icon: 'User',
          requiresAuth: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
      {
        path: 'wrong-book',
        name: 'user-wrong-book',
        component: () => import('@/views/user/WrongBookView.vue'),
        meta: {
          title: '错题本',
          titleKey: 'wrongBook.title',
          icon: 'Bookmark',
          requiresAuth: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
      // 错题本下级：写题 / 评测 / 题解整棵子树（复用统一工厂，不跳出个人中心）
      buildProblemContextRoutes({
        groupPath: 'wrong-book/:problemId',
        problemName: 'user-wrong-book-problem',
        submissionName: 'user-wrong-book-problem-submission',
        solutionPrefix: 'user-wrong-book',
        problemRoutePath: (route) => `/user/wrong-book/${String(route.params.problemId)}`,
        contextParents: [
          { titleKey: 'user.home', path: '/user' },
          { titleKey: 'wrongBook.title', path: '/user/wrong-book' },
        ],
      }),
      {
        path: 'security',
        name: 'user-security',
        component: () => import('@/views/user/SecurityView.vue'),
        meta: {
          title: '安全设置',
          titleKey: 'user.security',
          icon: 'Lock',
          requiresAuth: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
      {
        path: 'sessions',
        name: 'user-sessions',
        component: () => import('@/views/user/SessionsView.vue'),
        meta: {
          title: '会话管理',
          titleKey: 'user.sessions',
          icon: 'Odometer',
          requiresAuth: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
    ],
  },
]