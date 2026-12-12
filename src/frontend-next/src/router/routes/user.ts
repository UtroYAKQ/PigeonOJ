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
    component: () => import('@/views/user/UserCenterLayout.vue'),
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
        path: 'submissions',
        name: 'user-submissions',
        component: () => import('@/views/user/UserSubmissionsView.vue'),
        meta: {
          title: '最近提交',
          titleKey: 'userStats.recentSubmissions',
          icon: 'History',
          requiresAuth: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
      {
        path: 'solutions',
        name: 'user-solutions',
        component: () => import('@/views/user/UserSolutionsView.vue'),
        meta: {
          title: '我的题解',
          titleKey: 'userProfile.mySolutions',
          icon: 'Document',
          requiresAuth: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
      {
        path: 'solutions/:solutionId',
        name: 'user-solution-detail',
        component: () => import('@/views/community/SolutionDetailView.vue'),
        meta: {
          title: '题解详情',
          titleKey: 'problems.solutions.detailTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'userProfile.mySolutions', path: '/user/solutions' },
        },
      },
      {
        path: 'solutions/:solutionId/edit',
        name: 'user-solution-edit',
        component: () => import('@/views/community/SolutionEditorView.vue'),
        meta: {
          title: '编辑题解',
          titleKey: 'problems.solutions.editTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'userProfile.mySolutions', path: '/user/solutions' },
        },
      },
      {
        path: 'posts',
        name: 'user-posts',
        component: () => import('@/views/user/UserPlazaPostsView.vue'),
        meta: {
          title: '我的帖子',
          titleKey: 'userProfile.myPosts',
          icon: 'Message',
          requiresAuth: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
      {
        path: 'posts/:id',
        name: 'user-post-detail',
        component: () => import('@/views/community/PlazaPostDetailView.vue'),
        meta: {
          title: '帖子详情',
          titleKey: 'plaza.detailTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'userProfile.myPosts', path: '/user/posts' },
        },
      },
      {
        path: 'posts/:id/edit',
        name: 'user-post-edit',
        component: () => import('@/views/community/PlazaPostEditorView.vue'),
        meta: {
          title: '编辑帖子',
          titleKey: 'plaza.editTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'userProfile.myPosts', path: '/user/posts' },
        },
      },
      {
        // 最近提交详情：个人中心单一子路由，不跳题库上下文
        path: 'submissions/:id',
        name: 'user-submission-detail',
        component: () => import('@/views/problems/SubmissionView.vue'),
        meta: {
          title: '评测结果',
          titleKey: 'problems.submission.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'userStats.recentSubmissions', path: '/user/submissions' },
        },
      },
      {
        path: 'contests',
        name: 'user-contests',
        component: () => import('@/views/user/UserContestsView.vue'),
        meta: {
          title: '参加的比赛',
          titleKey: 'userHome.contests',
          icon: 'Trophy',
          requiresAuth: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
      {
        // 个人中心的比赛详情：保留在 /user 路由树下，详情页全屏工作台
        path: 'contests/public/:id',
        name: 'user-contest-public',
        component: () => import('@/views/contests/ContestDetailView.vue'),
        meta: {
          title: '比赛详情',
          titleKey: 'contests.detail.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'userHome.contests', path: '/user/contests' },
        },
      },
      {
        // 团队比赛详情：沿用团队上下文参数（teamId + cid），仍挂在 /user 路由树下
        path: 'contests/team/:teamId/:cid',
        name: 'user-contest-team',
        component: () => import('@/views/contests/ContestDetailView.vue'),
        meta: {
          title: '比赛详情',
          titleKey: 'contests.detail.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'userHome.contests', path: '/user/contests' },
        },
      },
      {
        path: 'social',
        name: 'user-social',
        component: () => import('@/views/user/SocialView.vue'),
        meta: {
          title: '社交',
          titleKey: 'user.social',
          icon: 'Users',
          requiresAuth: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
      {
        path: 'profile',
        name: 'user-profile',
        component: () => import('@/views/user/ProfileView.vue'),
        meta: {
          title: '账户设置',
          titleKey: 'user.account',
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
      // 最近提交的题目：写题 / 评测同样走 /user 子路由，不跳题库
      buildProblemContextRoutes({
        groupPath: 'problems/:problemId',
        problemName: 'user-problem',
        submissionName: 'user-problem-submission',
        solutionPrefix: 'user-problem',
        problemRoutePath: (route) => `/user/problems/${String(route.params.problemId)}`,
        contextParents: [
          { titleKey: 'user.home', path: '/user' },
          { titleKey: 'userStats.recentSubmissions', path: '/user/submissions' },
        ],
      }),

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