import { withRelatedPages, adminContexts } from './relatedPages'
import type { RouteRecordRaw } from 'vue-router'

import { useUserStore } from '@/stores/user'

/**
 * 管理后台路由（hidden：不在前台侧栏显示；入口在头像菜单）。
 * tutor 仅见「题目管理」，admin 见全部区块。
 */
export const adminRoutes: RouteRecordRaw[] = [
  {
    path: 'admin',
    redirect: () => {
      const userStore = useUserStore()
      return userStore.hasAnyRole(['admin']) ? '/admin/users' : '/admin/problems'
    },
    meta: {
      title: '管理后台',
      titleKey: 'nav.admin',
      icon: 'Monitor',
      roles: ['admin'],
      hidden: true,
    },
    children: withRelatedPages([
      {
        path: 'problems',
        name: 'admin-problems-section',
        meta: {
          title: '题目管理',
          titleKey: 'nav.problemsManage',
          icon: 'Collection',
          roles: ['admin'],
        },
        children: [
          {
            path: '',
            name: 'problem-mine',
            component: () => import('@/views/problems/ProblemMineView.vue'),
            meta: {
              title: '题目管理',
              titleKey: 'nav.problemsManage',
              icon: 'Collection',
              roles: ['admin'],
              requiresAuth: true,
            },
          },
          {
            path: 'new',
            name: 'problem-create',
            component: () => import('@/views/problems/ProblemStatementView.vue'),
            meta: {
              title: '创建题目',
              titleKey: 'problems.create.title',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.problemsManage', path: '/admin/problems' },
            },
          },
          {
            path: ':id/edit',
            redirect: (to) => `/admin/problems/${String(to.params.id)}/edit/statement`,
          },
          {
            path: ':id/edit/statement',
            name: 'problem-edit-statement',
            component: () => import('@/views/problems/ProblemStatementView.vue'),
            meta: {
              title: '编辑题目',
              titleKey: 'problems.create.editTitle',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.problemsManage', path: '/admin/problems' },
            },
          },
          {
            path: ':id/edit/cases',
            name: 'problem-edit-cases',
            component: () => import('@/views/problems/ProblemCasesView.vue'),
            meta: {
              title: '样例与测试点',
              titleKey: 'problems.wizard.cases',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.problemsManage', path: '/admin/problems' },
            },
          },
          {
            path: ':id/edit/verify',
            name: 'problem-edit-verify',
            component: () => import('@/views/problems/ProblemVerifyView.vue'),
            meta: {
              title: '验题与发布',
              titleKey: 'problems.wizard.verifyPublish',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.problemsManage', path: '/admin/problems' },
            },
          },
          {
            path: ':id/preview',
            name: 'problem-preview',
            component: () => import('@/views/problems/ProblemPreviewView.vue'),
            meta: {
              title: '题目预览',
              titleKey: 'problems.preview.title',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.problemsManage', path: '/admin/problems' },
            },
          },
          {
            // 题目管理 · 提交列表（全员提交，题目管理角色可见）
            path: ':id/submissions',
            name: 'problem-submissions',
            component: () => import('@/views/problems/ProblemSubmissionsView.vue'),
            meta: {
              title: '提交列表',
              titleKey: 'problems.submissionsManage.title',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.problemsManage', path: '/admin/problems' },
            },
          },
          {
            // 题目管理 · 提交评测详情（面包屑回当前题目的提交列表）
            path: ':id/submissions/:sid',
            name: 'problem-submission-detail',
            component: () => import('@/views/problems/ProblemSubmissionDetailView.vue'),
            meta: {
              title: '评测结果',
              titleKey: 'problems.submission.title',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: {
                titleKey: 'problems.submissionsManage.title',
                path: (route) => `/admin/problems/${String(route.params.id)}/submissions`,
              },
            },
          },
        ],
      },
      {
        path: 'problem-sets',
        name: 'admin-problem-sets-section',
        meta: {
          title: '题单管理',
          titleKey: 'nav.problemSetsManage',
          icon: 'Document',
          roles: ['admin'],
        },
        children: [
          {
            path: '',
            name: 'admin-problem-sets',
            component: () => import('@/views/admin/AdminProblemSetsView.vue'),
            meta: {
              title: '题单管理',
              titleKey: 'nav.problemSetsManage',
              icon: 'Document',
              roles: ['admin'],
              requiresAuth: true,
            },
          },
          {
            path: 'new',
            name: 'problem-set-create',
            component: () => import('@/views/admin/AdminProblemSetFormView.vue'),
            meta: {
              title: '新建题单',
              titleKey: 'problemSets.list.createTitle',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.problemSetsManage', path: '/admin/problem-sets' },
            },
          },
          {
            path: ':id/edit',
            name: 'problem-set-edit',
            component: () => import('@/views/admin/AdminProblemSetFormView.vue'),
            meta: {
              title: '编辑题单',
              titleKey: 'problemSets.detail.editTitle',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.problemSetsManage', path: '/admin/problem-sets' },
            },
          },
          {
            // 题单详情（统一用后台题单详情页：左题单说明 + 右题目列表；组织题单由 query.org 走组织端点）
            path: ':id',
            name: 'admin-problem-set-detail',
            component: () => import('@/views/admin/AdminProblemSetDetailView.vue'),
            meta: {
              title: '题单详情',
              titleKey: 'problemSets.detail.title',
              roles: ['admin'],
              requiresAuth: true,
              hidden: true,
              contextPage: true,
            },
          },
          {
            // 题单管理内的题目预览（只读题面，不进入写题页 / 不跳题库）
            // 面包屑：管理后台 / 题单管理 / 题单详情 / 题目预览（父级动态解析到当前题单详情）
            // 参数命名与前台题单上下文一致：:setId=题单 :problemId=题目（预览组件按上下文取参）
            path: ':setId/problems/:problemId/preview',
            name: 'admin-problem-set-problem-preview',
            component: () => import('@/views/problems/ProblemPreviewView.vue'),
            meta: {
              title: '题目预览',
              titleKey: 'problems.preview.title',
              roles: ['admin'],
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: {
                titleKey: 'problemSets.detail.title',
                path: (route) => `/admin/problem-sets/${String(route.params.setId)}`,
              },
            },
          },
        ],
      },
      {
        path: 'virtual-sessions',
        name: 'admin-virtual-sessions',
        component: () => import('@/views/admin/AdminVirtualSessionsView.vue'),
        meta: {
          title: '虚拟参赛管理',
          titleKey: 'nav.virtualManage',
          icon: 'Timer',
          roles: ['admin'],
          requiresAuth: true,
        },
      },
      {
        path: 'virtual-sessions/:sessionId',
        name: 'admin-virtual-detail',
        component: () => import('@/views/admin/AdminVirtualDetailView.vue'),
        meta: {
          title: '场次详情',
          titleKey: 'admin.virtual.detail',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'nav.virtualManage', path: '/admin/virtual-sessions' },
        },
      },
      {
        path: 'homeworks',
        name: 'admin-homeworks',
        component: () => import('@/views/admin/AdminHomeworksView.vue'),
        meta: {
          title: '作业管理',
          titleKey: 'nav.homeworksManage',
          icon: 'ListChecks',
          roles: ['admin'],
          requiresAuth: true,
        },
      },
      {
        path: 'homeworks/:homeworkId',
        name: 'admin-homework-detail',
        component: () => import('@/views/admin/AdminHomeworkDetailView.vue'),
        meta: {
          title: '作业详情',
          titleKey: 'admin.homeworks.detail',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'nav.homeworksManage', path: '/admin/homeworks' },
        },
      },
      {
        path: 'homeworks/:homeworkId/problems/:problemId/preview',
        name: 'admin-homework-problem-preview',
        component: () => import('@/views/problems/ProblemPreviewView.vue'),
        meta: {
          title: '题目预览',
          titleKey: 'problems.preview.title',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'admin.homeworks.detail',
            path: (route) => `/admin/homeworks/${String(route.params.homeworkId)}`,
          },
        },
      },
      {
        path: 'contests',
        name: 'admin-contests',
        component: () => import('@/views/admin/AdminContestsView.vue'),
        meta: {
          title: '比赛管理',
          titleKey: 'nav.contestsManage',
          icon: 'Trophy',
          roles: ['admin'],
        },
      },
      {
        path: 'contests/create',
        name: 'admin-contest-create',
        component: () => import('@/views/admin/AdminContestBasicView.vue'),
        meta: {
          title: '创建比赛',
          titleKey: 'contests.list.createTitle',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'nav.contestsManage', path: '/admin/contests' },
        },
      },
      {
        // 赛时工具页：公告 / 赛后解榜 / 滚榜大屏入口（管理动线，不进前台）
        path: 'contests/:cid/tools',
        name: 'admin-contest-tools',
        component: () => import('@/views/admin/AdminContestToolsView.vue'),
        meta: {
          title: '赛时工具',
          titleKey: 'contests.tools.title',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'nav.contestsManage', path: '/admin/contests' },
        },
      },
      {
        // 后台真实榜单：独立管理页（含封榜期成绩），不跳前台比赛详情
        path: 'contests/:cid/board',
        name: 'admin-contest-board',
        component: () => import('@/views/admin/AdminContestRealBoardView.vue'),
        meta: {
          title: '真实榜单',
          titleKey: 'contests.tools.realBoard',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'contests.tools.title',
            path: (route) => `/admin/contests/${String(route.params.cid)}/tools`,
          },
        },
      },
      {
        path: 'contests/:cid/submissions/:sid',
        name: 'admin-contest-submission',
        component: () => import('@/views/contests/ContestSubmissionView.vue'),
        meta: {
          titleKey: 'problems.submission.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'contests.tools.realBoard',
            path: (route) => `/admin/contests/${route.params.cid}/board`,
          },
        },
      },
      {
        path: 'contests/:cid/edit/basic',
        name: 'admin-contest-edit-basic',
        component: () => import('@/views/admin/AdminContestBasicView.vue'),
        meta: {
          title: '编辑比赛',
          titleKey: 'contests.list.editTitle',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'nav.contestsManage', path: '/admin/contests' },
        },
      },
      {
        path: 'contests/:cid/edit/problems',
        meta: { roles: ['admin'], requiresAuth: true, hidden: true, contextPage: true },
        children: [
          {
            path: '',
            name: 'admin-contest-edit-problems',
            component: () => import('@/views/admin/AdminContestArrangeView.vue'),
            meta: {
              title: '编排题目',
              titleKey: 'contests.wizard.arrange',
              breadcrumbParent: { titleKey: 'nav.contestsManage', path: '/admin/contests' },
            },
          },
          {
            path: ':problemId/preview',
            name: 'admin-contest-arrange-preview',
            component: () => import('@/views/problems/ProblemPreviewView.vue'),
            meta: {
              title: '题目预览',
              titleKey: 'problems.preview.title',
              breadcrumbParent: [
                { titleKey: 'nav.contestsManage', path: '/admin/contests' },
                {
                  titleKey: 'contests.wizard.arrange',
                  path: (route) => route.query.from === 'wizard'
                    ? `/admin/contests/${route.params.cid}/edit/problems`
                    : `/admin/contests/${route.params.cid}/tools?tab=problems`,
                },
              ],
            },
          },
        ],
      },
      {
        path: 'teams',
        name: 'admin-teams-section',
        meta: {
          title: '团队管理',
          titleKey: 'nav.teamsManage',
          icon: 'UserFilled',
          roles: ['admin'],
        },
        children: [
          {
            path: '',
            name: 'admin-teams',
            component: () => import('@/views/admin/AdminTeamsView.vue'),
            meta: {
              title: '团队管理',
              titleKey: 'nav.teamsManage',
              icon: 'UserFilled',
              roles: ['admin'],
              requiresAuth: true,
            },
          },
          {
            // 团队管理详情（只读浏览：成员 / 团队题库 / 团队题单 / 团队比赛）
            path: ':id',
            name: 'admin-team-detail',
            component: () => import('@/views/admin/AdminTeamDetailView.vue'),
            meta: {
              title: '团队详情',
              titleKey: 'admin.teams.detailTitle',
              roles: ['admin'],
              requiresAuth: true,
              hidden: true,
              contextPage: true,
            },
          },
        ],
      },
      {
        path: 'orgs',
        name: 'admin-orgs-section',
        meta: {
          title: '组织管理',
          titleKey: 'nav.orgsManage',
          icon: 'OfficeBuilding',
          roles: ['admin'],
        },
        children: [
          {
            path: '',
            name: 'admin-orgs',
            component: () => import('@/views/admin/AdminOrgsView.vue'),
            meta: {
              title: '组织管理',
              titleKey: 'nav.orgsManage',
              icon: 'OfficeBuilding',
              roles: ['admin'],
              requiresAuth: true,
            },
          },
          {
            path: ':id',
            name: 'admin-org-detail',
            component: () => import('@/views/orgs/OrgDetailView.vue'),
            meta: {
              title: '组织详情',
              titleKey: 'admin.orgs.detailTitle',
              roles: ['admin'],
              requiresAuth: true,
              hidden: true,
              contextPage: true,
            },
          },
        ],
      },
      {
        path: 'solutions',
        name: 'admin-solutions',
        component: () => import('@/views/admin/AdminSolutionsView.vue'),
        meta: {
          title: '题解管理',
          titleKey: 'nav.solutionsManage',
          icon: 'Document',
          roles: ['admin'],
        },
      },
      {
        // 题解详情：正文 + 评论区治理（列表行跳转，不再弹窗预览）
        path: 'solutions/:id',
        name: 'admin-solution-detail',
        component: () => import('@/views/admin/AdminSolutionDetailView.vue'),
        meta: {
          title: '题解详情',
          titleKey: 'admin.solutions.detailTitle',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'nav.solutionsManage',
            path: '/admin/solutions',
          },
        },
      },
      // 旧后台 /admin/codes 链接重定向到 /admin/plaza
      { path: 'codes', redirect: '/admin/plaza' },
      { path: 'codes/:id', redirect: (to) => `/admin/plaza/${String(to.params.id)}` },
      {
        path: 'plaza',
        name: 'admin-plaza',
        component: () => import('@/views/admin/AdminPlazaView.vue'),
        meta: {
          title: '广场管理',
          titleKey: 'nav.plazaManage',
          icon: 'Plaza',
          roles: ['admin'],
        },
      },
      {
        // 广场内容管理详情：说明 + 评论区治理（列表行跳转，不再弹窗预览）
        path: 'plaza/:id',
        name: 'admin-plaza-detail',
        component: () => import('@/views/admin/AdminPlazaPostDetailView.vue'),
        meta: {
          title: '广场内容详情',
          titleKey: 'admin.plaza.detailTitle',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'nav.plazaManage',
            path: '/admin/plaza',
          },
        },
      },
      {
        path: 'users',
        meta: { roles: ['admin'], requiresAuth: true },
        children: [
          {
            path: '',
            name: 'admin-users',
            component: () => import('@/views/admin/AdminUsersView.vue'),
            meta: { title: '用户管理', titleKey: 'nav.users', icon: 'User' },
          },
          {
            path: ':id',
            name: 'admin-user-profile',
            component: () => import('@/views/user/UserPublicView.vue'),
            meta: {
              title: '用户主页',
              titleKey: 'userProfile.title',
              contextPage: true,
              requiresAuth: true,
              hidden: true,
              breadcrumbParent: { titleKey: 'nav.users', path: '/admin/users' },
            },
          },
        ],
      },
      {
        // 首页配置：轮播海报 + 系统公告（独立面板，不经通用配置表格）
        path: 'home',
        name: 'admin-home-config',
        component: () => import('@/views/admin/AdminHomeView.vue'),
        meta: {
          title: '首页配置',
          titleKey: 'nav.homeConfig',
          icon: 'Picture',
          roles: ['admin'],
        },
      },
      {
        // 在线用户面板：5 分钟窗口内有认证活动的有效会话（15s 轮询）
        path: 'online',
        name: 'admin-online-users',
        component: () => import('@/views/admin/AdminOnlineUsersView.vue'),
        meta: {
          title: '在线用户',
          titleKey: 'nav.onlineUsers',
          icon: 'Aim',
          roles: ['admin'],
        },
      },
      {
        // 全站提交面板：提交类型 / 用户 / 题目 / 状态 / 语言筛选（admin）
        path: 'submissions',
        name: 'admin-submissions',
        component: () => import('@/views/admin/AdminSubmissionsView.vue'),
        meta: {
          title: '提交查看',
          titleKey: 'nav.submissionsManage',
          icon: 'Document',
          roles: ['admin'],
        },
      },
      {
        // 提交查看 · 题目预览（复用预览组件；返回与面包屑挂回提交查看，不入题目管理动线）
        path: 'submissions/problems/:problemId/preview',
        name: 'admin-submission-problem-preview',
        component: () => import('@/views/problems/ProblemPreviewView.vue'),
        meta: {
          title: '题目预览',
          titleKey: 'problems.preview.title',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          backFallback: '/admin/submissions',
          backLabelKey: 'nav.submissionsManage',
          breadcrumbParent: {
            titleKey: 'nav.submissionsManage',
            path: '/admin/submissions',
          },
        },
      },
      {
        // 提交查看 · 评测详情（复用题目管理详情组件，problemId 参数名对齐；
        // 返回与面包屑挂回提交查看，不入题目管理动线）
        path: 'submissions/problems/:problemId/submissions/:sid',
        name: 'admin-submission-detail',
        component: () => import('@/views/problems/ProblemSubmissionDetailView.vue'),
        meta: {
          title: '评测结果',
          titleKey: 'problems.submission.title',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          backFallback: '/admin/submissions',
          backLabelKey: 'nav.submissionsManage',
          breadcrumbParent: {
            titleKey: 'nav.submissionsManage',
            path: '/admin/submissions',
          },
        },
      },
      {
        path: 'configs',
        name: 'admin-configs',
        component: () => import('@/views/admin/AdminConfigsView.vue'),
        meta: { title: '系统配置', titleKey: 'nav.configs', icon: 'Setting', roles: ['admin'] },
      },
      {
        path: 'resources',
        name: 'admin-resources',
        component: () => import('@/views/admin/AdminResourcesView.vue'),
        meta: { title: '资源管理', titleKey: 'nav.resources', icon: 'HardDrive', roles: ['admin'] },
      },
      {
        path: 'logs',
        name: 'admin-logs',
        component: () => import('@/views/admin/AdminLogsView.vue'),
        meta: { title: '日志', titleKey: 'nav.logs', icon: 'Document', roles: ['admin'] },
      },
      {
        path: 'sandbox',
        name: 'admin-sandbox',
        component: () => import('@/views/admin/AdminSandboxView.vue'),
        meta: { title: '沙箱状态', titleKey: 'nav.sandbox', icon: 'Odometer', roles: ['admin'] },
      },
      {
        path: 'server-status',
        name: 'admin-server-status',
        component: () => import('@/views/admin/AdminServerStatusView.vue'),
        meta: {
          title: '服务器状态',
          titleKey: 'nav.serverStatus',
          icon: 'Server',
          roles: ['admin'],
        },
      },
      {

        path: 'announcements',
        name: 'admin-announcements',
        component: () => import('@/views/admin/AdminAnnouncementsView.vue'),
        meta: { titleKey: 'inbox.publish', icon: 'Megaphone', roles: ['admin'] },
      },
      {
        path: 'reports',
        name: 'admin-reports',
        component: () => import('@/views/admin/AdminReportsView.vue'),
        meta: { title: '举报管理', titleKey: 'nav.reports', icon: 'Warning', roles: ['admin'] },
      },
      {
        path: 'reports/problems/:problemId/preview',
        name: 'admin-report-problem-preview',
        component: () => import('@/views/problems/ProblemPreviewView.vue'),
        meta: {
          titleKey: 'problems.preview.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          backFallback: '/admin/reports',
          breadcrumbParent: { titleKey: 'nav.reports', path: '/admin/reports' },
        },
      },
      {
        // 旧详情入口统一收敛到“查看原帖”
        path: 'reports/:id',
        redirect: (to) => `/admin/reports/${String(to.params.id)}/content`,
      },
      {
        // 查看原帖：题解 / 广场内容原文，评论举报则显示“上层原文 + 被举报评论 + 其他评论”
        path: 'reports/:id/content',
        name: 'admin-report-content',
        component: () => import('@/views/admin/AdminReportDetailView.vue'),
        meta: {
          title: '查看原帖',
          titleKey: 'admin.reports.viewTarget',
          roles: ['admin'],
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'nav.reports',
            path: '/admin/reports',
          },
        },
      },
      {
        path: 'tags',
        name: 'admin-tags',
        component: () => import('@/views/admin/AdminTagsView.vue'),
        meta: {
          title: '标签管理',
          titleKey: 'nav.tags',
          icon: 'PriceTag',
          roles: ['admin'],
        },
      },
    ], adminContexts, '/admin'),
  },
]
