import type { RouteRecordRaw } from 'vue-router'

import { buildProblemContextRoutes } from './problemContextRoutes'


/**
 * 前台布局子路由（侧边栏菜单数据源）。
 * meta.titleKey 驱动侧栏 / 浏览器标题；meta.hidden 从侧栏隐藏。
 */
export const frontRoutes: RouteRecordRaw[] = [
  {
    path: '',
    name: 'home',
    component: () => import('@/views/HomeView.vue'),
    meta: { title: '首页', titleKey: 'nav.home', icon: 'HomeFilled' },
  },
  {
    path: 'problems',
    redirect: '/problems/list',
    meta: { title: '题库', titleKey: 'nav.problems', icon: 'Collection' },
    children: [
      {
        path: 'list',
        name: 'problems',
        component: () => import('@/views/problems/ProblemListView.vue'),
        meta: { title: '题库', titleKey: 'nav.problems', icon: 'Collection', keepAlive: true },
      },
      buildProblemContextRoutes({
        groupPath: ':problemId',
        problemName: 'problem-detail',
        submissionName: 'submission-detail',
        solutionPrefix: 'problem',
        problemRoutePath: (route) => `/problems/${String(route.params.problemId)}`,
        contextParents: [],
      }),
    ],
  },
  {
    path: 'problem-sets',
    redirect: '/problem-sets/list',
    meta: { title: '题单', titleKey: 'nav.problemSets', icon: 'Document' },
    children: [
      {
        path: 'list',
        name: 'problem-sets',
        component: () => import('@/views/problemsets/ProblemSetListView.vue'),
        meta: { title: '题单', titleKey: 'nav.problemSets', icon: 'Document', keepAlive: true },
      },
      {
        path: ':id',
        name: 'problem-set-detail',
        component: () => import('@/views/problemsets/ProblemSetDetailView.vue'),
        meta: {
          title: '题单详情',
          titleKey: 'problemSets.detail.title',
          hidden: true,
          contextPage: true,
        },
      },
      buildProblemContextRoutes({
        groupPath: ':setId/problems/:problemId',
        problemName: 'problem-set-problem',
        submissionName: 'problem-set-submission',
        solutionPrefix: 'problem-set',
        problemRoutePath: (route) =>
          `/problem-sets/${String(route.params.setId)}/problems/${String(route.params.problemId)}`,
        contextParents: [
          {
            titleKey: 'problemSets.detail.title',
            path: (route) => `/problem-sets/${String(route.params.setId)}`,
          },
        ],
      }),
    ],
  },
  {
    path: 'contests',
    redirect: '/contests/list',
    meta: {
      title: '比赛',
      titleKey: 'nav.contests',
      icon: 'Trophy',
      breadcrumbSkip: true,
    },
    children: [
      {
        path: 'list',
        name: 'contests',
        component: () => import('@/views/contests/ContestListView.vue'),
        meta: { title: '比赛', titleKey: 'nav.contests', icon: 'Trophy', keepAlive: true },
      },
      {
        path: ':id',
        name: 'contest-detail',
        component: () => import('@/views/contests/ContestDetailView.vue'),
        meta: {
          title: '比赛详情',
          titleKey: 'contests.detail.title',
          hidden: true,
          contextPage: true,
        },
      },
      buildProblemContextRoutes({
        groupPath: ':cid/problems/:problemId',
        problemName: 'contest-problem',
        submissionName: 'contest-submission',
        solutionPrefix: 'contest',
        contestGate: true,
        problemRoutePath: (route) =>
          `/contests/${String(route.params.cid)}/problems/${String(route.params.problemId)}`,
        contextParents: [
          {
            titleKey: 'contests.detail.title',
            path: (route) => `/contests/${String(route.params.cid)}?tab=problems`,
          },
        ],
      }),
      {
        // 比赛提交记录的评测结果：经比赛统一入口端点（赛后开放），
        // 不跳出比赛上下文；面包屑回比赛详情页
        path: ':cid/submissions/:sid',
        name: 'contest-submission-detail',
        component: () => import('@/views/contests/ContestSubmissionView.vue'),
        meta: {
          title: '评测结果',
          titleKey: 'problems.submission.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'contests.detail.title',
            path: (route) => `/contests/${String(route.params.cid)}?tab=submissions`,
          },
        },
      },
    ],
  },
  {
    path: 'teams',
    redirect: '/teams/mine',
    meta: { title: '团队', titleKey: 'nav.teams', icon: 'UserFilled', breadcrumbSkip: true },
    children: [
      {
        path: 'mine',
        name: 'teams',
        component: () => import('@/views/teams/TeamListView.vue'),
        meta: {
          title: '团队',
          titleKey: 'nav.teams',
          icon: 'UserFilled',
          requiresAuth: true,
          keepAlive: true,
        },
      },
      {
        path: 'invites/:token',
        name: 'team-invite',
        component: () => import('@/views/teams/TeamInviteView.vue'),
        meta: {
          title: '团队邀请',
          titleKey: 'teams.invite.title',
          hidden: true,
          contextPage: true,
        },
      },
      {
        path: ':id',
        name: 'team-detail',
        component: () => import('@/views/teams/TeamDetailView.vue'),
        meta: {
          title: '团队详情',
          titleKey: 'teams.detail.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'nav.teams', path: '/teams/mine' },
        },
      },
      {
        // 团队题单创建页：新建 / 引用我的题单（引用 tab 仅 tutor / admin）
        path: ':teamId/sets/new',
        name: 'team-set-create',
        component: () => import('@/views/teams/TeamSetCreateView.vue'),
        meta: {
          title: '新建题单',
          titleKey: 'teams.space.createSet',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        },
      },
      {
        // 团队题目引用页：团队题目 = 引用制（tutor / admin 引用本人题目）
        path: ':teamId/problems/new',
        name: 'team-problem-reference',
        component: () => import('@/views/teams/TeamProblemReferenceView.vue'),
        meta: {
          title: '引用题目',
          titleKey: 'teams.space.referenceProblem',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        },
      },
      {
        // 团队比赛创建页：精简表单，编排题目在比赛编辑页进行
        path: ':teamId/contests/new',
        name: 'team-contest-create',
        component: () => import('@/views/teams/TeamContestCreateView.vue'),
        meta: {
          title: '创建比赛',
          titleKey: 'teams.space.createContest',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        },
      },
      {
        path: ':teamId/contests/:cid/tools',
        name: 'team-contest-tools',
        component: () => import('@/views/admin/AdminContestToolsView.vue'),
        meta: {
          title: '赛时工具',
          titleKey: 'contests.tools.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        },
      },
      {
        // 团队后台真实榜单：独立管理页（含封榜期成绩），不跳前台比赛详情
        path: ':teamId/contests/:cid/board',
        name: 'team-contest-board',
        component: () => import('@/views/admin/AdminContestRealBoardView.vue'),
        meta: {
          title: '真实榜单',
          titleKey: 'contests.tools.realBoard',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: [
            {
              titleKey: 'teams.detail.title',
              path: (route) => `/teams/${String(route.params.teamId)}`,
            },
            {
              titleKey: 'contests.tools.title',
              path: (route) =>
                `/teams/${String(route.params.teamId)}/contests/${String(route.params.cid)}/tools`,
            },
          ],
        },
      },
      {
        path: ':teamId/contests/:cid/edit/basic',
        name: 'team-contest-edit-basic',
        component: () => import('@/views/admin/AdminContestBasicView.vue'),
        meta: {
          title: '编辑比赛',
          titleKey: 'contests.list.editTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        },
      },
      {
        path: ':teamId/contests/:cid/edit/problems',
        name: 'team-contest-edit-problems',
        component: () => import('@/views/admin/AdminContestArrangeView.vue'),
        meta: {
          title: '编排题目',
          titleKey: 'contests.wizard.arrange',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        },
      },
      {
        // 团队比赛详情（限界上下文：路由隔离；数据仍复用比赛统一端点并叠加团队门控）
        path: ':teamId/contests/:cid',
        name: 'team-contest-detail',
        component: () => import('@/views/contests/ContestDetailView.vue'),
        meta: {
          title: '比赛详情',
          titleKey: 'contests.detail.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        },
      },
      buildProblemContextRoutes({
        groupPath: ':teamId/contests/:cid/problems/:problemId',
        problemName: 'team-contest-problem',
        submissionName: 'team-contest-problem-submission',
        solutionPrefix: 'team-contest',
        contestGate: true,
        problemRoutePath: (route) =>
          `/teams/${String(route.params.teamId)}/contests/${String(route.params.cid)}/problems/${String(route.params.problemId)}`,
        contextParents: [
          {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
          {
            titleKey: 'contests.detail.title',
            path: (route) =>
              `/teams/${String(route.params.teamId)}/contests/${String(route.params.cid)}?tab=problems`,
          },
        ],
      }),
      {
        // 团队比赛提交记录的评测结果
        path: ':teamId/contests/:cid/submissions/:sid',
        name: 'team-contest-submission-detail',
        component: () => import('@/views/contests/ContestSubmissionView.vue'),
        meta: {
          title: '评测结果',
          titleKey: 'problems.submission.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: [
            {
              titleKey: 'teams.detail.title',
              path: (route) => `/teams/${String(route.params.teamId)}`,
            },
            {
              titleKey: 'contests.detail.title',
              path: (route) =>
                `/teams/${String(route.params.teamId)}/contests/${String(route.params.cid)}?tab=submissions`,
            },
          ],
        },
      },
      {
        // 团队题单编排（与后台题单详情同款页面；候选源走团队 arrangeable 端点）
        path: ':teamId/sets/:setId/arrange',
        name: 'team-set-arrange',
        component: () => import('@/views/admin/AdminProblemSetDetailView.vue'),
        meta: {
          title: '编排题目',
          titleKey: 'problemSets.detail.arrangeTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        },
      },
      {
        // 团队题单详情（限界上下文：读 / 交题 / 自测均走团队端点，不走题单统一入口）
        // 复用题单详情组件，按上下文取参（route.params.teamId 分派团队端点与路由）
        path: ':teamId/sets/:setId',
        name: 'team-set-detail',
        component: () => import('@/views/problemsets/ProblemSetDetailView.vue'),
        meta: {
          title: '团队题单详情',
          titleKey: 'problemSets.detail.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        },
      },
      {
        // 团队题单提交记录的评测结果（仅团队管理者可从提交记录进入）
        path: ':teamId/sets/:setId/submissions/:sid',
        name: 'team-set-submission-detail',
        component: () => import('@/views/problemsets/TeamSetSubmissionView.vue'),
        meta: {
          title: '评测结果',
          titleKey: 'problems.submission.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: [
            {
              titleKey: 'teams.detail.title',
              path: (route) => `/teams/${String(route.params.teamId)}`,
            },
            {
              titleKey: 'problemSets.detail.title',
              // 提交详情只从提交记录进入；面包屑返回带 tab=submissions，避免回到信息 tab
              path: (route) =>
                `/teams/${String(route.params.teamId)}/sets/${String(route.params.setId)}?tab=submissions`,
            },
          ],
        },
      },
      buildProblemContextRoutes({
        groupPath: ':teamId/sets/:setId/problems/:problemId',
        problemName: 'team-set-problem',
        submissionName: 'team-set-problem-submission',
        solutionPrefix: 'team-set',
        problemRoutePath: (route) =>
          `/teams/${String(route.params.teamId)}/sets/${String(route.params.setId)}/problems/${String(route.params.problemId)}`,
        contextParents: [
          {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
          {
            titleKey: 'problemSets.detail.title',
            path: (route) =>
              `/teams/${String(route.params.teamId)}/sets/${String(route.params.setId)}`,
          },
        ],
      }),
      buildProblemContextRoutes({
        groupPath: ':teamId/problems/:problemId',
        problemName: 'team-problem',
        submissionName: 'team-problem-submission',
        solutionPrefix: 'team',
        problemRoutePath: (route) =>
          `/teams/${String(route.params.teamId)}/problems/${String(route.params.problemId)}`,
        contextParents: [
          {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
        ],
      }),
    ],
  },
  {
    path: 'codes',
    meta: { title: '代码广场', titleKey: 'nav.codePlaza', icon: 'Code' },
    // 进入代码广场/代码详情时提前预热语法高亮，避免代码块先以纯文本渲染
    beforeEnter: () => {
      void import('@/components/ui/code-block/highlighter')
        .then(({ preloadCodeHighlighting }) => preloadCodeHighlighting())
        .catch(() => {})
    },
    children: [
      {
        path: '',
        name: 'codes',
        component: () => import('@/views/community/CodePlazaView.vue'),
        meta: {
          title: '代码广场',
          titleKey: 'nav.codePlaza',
          icon: 'Code',
          keepAlive: true,
        },
      },
      {
        path: 'new',
        name: 'code-share-new',
        component: () => import('@/views/community/CodeShareEditorView.vue'),
        meta: {
          title: '分享代码',
          titleKey: 'codes.createTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'nav.codePlaza', path: '/codes' },
        },
      },
      {
        path: ':id',
        component: () => import('@/views/community/CodeShareDetailLayout.vue'),
        meta: {
          hidden: true,
          contextPage: true,
        },
        children: [
          {
            path: '',
            name: 'code-share-detail',
            component: () => import('@/views/community/CodeShareDetailView.vue'),
            meta: {
              title: '代码分享详情',
              titleKey: 'codes.detailTitle',
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.codePlaza', path: '/codes' },
            },
          },
          {
            path: 'edit',
            name: 'code-share-edit',
            component: () => import('@/views/community/CodeShareEditorView.vue'),
            meta: {
              title: '编辑分享',
              titleKey: 'codes.editTitle',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: [
                {
                  titleKey: 'codes.detailTitle',
                  path: (route) => `/codes/${route.params.id}`,
                },
                { titleKey: 'nav.codePlaza', path: '/codes' },
              ],
            },
          },
        ],
      },
    ],
  },
  {
    path: 'orgs',
    redirect: '/orgs/mine',
    meta: { title: '组织', titleKey: 'nav.orgs', icon: 'OfficeBuilding' },
    children: [
      {
        path: 'mine',
        name: 'orgs',
        component: () => import('@/views/orgs/OrgListView.vue'),
        meta: {
          title: '组织',
          titleKey: 'nav.orgs',
          icon: 'OfficeBuilding',
          requiresAuth: true,
          keepAlive: true,
          breadcrumbParent: { titleKey: 'user.home', path: '/user' },
        },
      },
      {
        path: ':orgId/problems/new',
        name: 'org-problem-create',
        component: () => import('@/views/problems/ProblemStatementView.vue'),
        meta: {
          title: '创建题目',
          titleKey: 'problems.create.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'orgs.detail.title',
            path: (route) => `/orgs/${String(route.params.orgId)}`,
          },
        },
      },
      {
        path: ':orgId/problems/:problemId/edit/statement',
        name: 'org-problem-edit-statement',
        component: () => import('@/views/problems/ProblemStatementView.vue'),
        meta: {
          title: '编辑题目',
          titleKey: 'problems.create.editTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'orgs.detail.title',
            path: (route) => `/orgs/${String(route.params.orgId)}`,
          },
        },
      },
      {
        path: ':orgId/problems/:problemId/edit/cases',
        name: 'org-problem-edit-cases',
        component: () => import('@/views/problems/ProblemCasesView.vue'),
        meta: {
          title: '样例与测试点',
          titleKey: 'problems.wizard.cases',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'orgs.detail.title',
            path: (route) => `/orgs/${String(route.params.orgId)}`,
          },
        },
      },
      {
        path: ':orgId/problems/:problemId/edit/verify',
        name: 'org-problem-edit-verify',
        component: () => import('@/views/problems/ProblemVerifyView.vue'),
        meta: {
          title: '验题',
          titleKey: 'problems.wizard.verifyPublish',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'orgs.detail.title',
            path: (route) => `/orgs/${String(route.params.orgId)}`,
          },
        },
      },
      buildProblemContextRoutes({
        groupPath: ':orgId/problems/:problemId',
        problemName: 'org-problem',
        submissionName: 'org-problem-submission',
        solutionPrefix: 'org',
        problemRoutePath: (route) =>
          `/orgs/${String(route.params.orgId)}/problems/${String(route.params.problemId)}`,
        contextParents: [
          {
            titleKey: 'orgs.detail.title',
            path: (route) => `/orgs/${String(route.params.orgId)}`,
          },
        ],
      }),
      {
        path: ':orgId',
        name: 'org-detail',
        component: () => import('@/views/orgs/OrgDetailView.vue'),
        meta: {
          title: '组织详情',
          titleKey: 'orgs.detail.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
        },
      },
    ],
  },
]
