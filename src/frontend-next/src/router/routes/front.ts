import { withRelatedPages, frontContexts } from './relatedPages'
import type { RouteRecordRaw } from 'vue-router'

import { buildProblemContextRoutes, buildVirtualProblemRoute } from './problemContextRoutes'


/**
 * 前台布局子路由（侧边栏菜单数据源）。
 * meta.titleKey 驱动侧栏 / 浏览器标题；meta.hidden 从侧栏隐藏。
 */
export const frontRoutes: RouteRecordRaw[] = withRelatedPages([
  {
    path: '',
    name: 'home',
    component: () => import('@/views/HomeView.vue'),
    meta: { title: '首页', titleKey: 'nav.home', icon: 'HomeFilled' },
  },
  {
    path: 'inbox',
    meta: { hidden: true, requiresAuth: true },
    children: withRelatedPages(
      [
        {
          path: '',
          name: 'inbox',
          component: () => import('@/views/inbox/InboxView.vue'),
          meta: { titleKey: 'inbox.title', hidden: true, requiresAuth: true },
        },
      ],
      { '/inbox': 'inbox.title' },
      '/inbox',
    ),
  },
  {
    path: 'users/:id',
    name: 'user-public-profile',
    component: () => import('@/views/user/UserPublicView.vue'),
    meta: {
      title: '用户主页',
      titleKey: 'userProfile.title',
      contextPage: true,
      hidden: true,
      breadcrumbParent: { titleKey: 'nav.home', path: '/' },
    },
  },
  {
    path: 'verify/:token/submissions/:id',
    name: 'verify-invite-submission',
    component: () => import('@/views/problems/SubmissionView.vue'),
    meta: {
      titleKey: 'problems.submission.title',
      requiresAuth: true,
      hidden: true,
      contextPage: true,
      breadcrumbParent: {
        titleKey: 'problems.verify.title',
        path: (route) => `/verify/${String(route.params.token)}`,
      },
    },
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
        meta: { title: '题库', titleKey: 'nav.problems', icon: 'Collection' },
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
        meta: { title: '题单', titleKey: 'nav.problemSets', icon: 'Document' },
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
        meta: { title: '比赛', titleKey: 'nav.contests', icon: 'Trophy' },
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
      buildVirtualProblemRoute(':cid', 'contest-virtual-problem'),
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
      buildVirtualProblemRoute(':teamId/contests/:cid', 'team-contest-virtual-problem', [
        { titleKey: 'teams.detail.title', path: (route) => `/teams/${String(route.params.teamId)}` },
      ]),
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
      {
        path: ':teamId/homeworks/new',
        name: 'team-homework-create',
        component: () => import('@/views/teams/HomeworkCreateView.vue'),
        meta: {
          titleKey: 'teams.hw.create',
          requiresAuth: true,
          hidden: true,
          breadcrumbParent: [{
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}?tab=homework`,
          }],
        },
      },
      {
        path: ':teamId/homeworks/:homeworkId',
        name: 'team-homework',
        component: () => import('@/views/teams/HomeworkView.vue'),
        meta: {
          titleKey: 'teams.hw.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: [{
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}?tab=homework`,
          }],
        },
      },
      {
        path: ':teamId/homeworks/:homeworkId/submissions/:sid',
        name: 'team-homework-submission',
        component: () => import('@/views/teams/HomeworkSubmissionView.vue'),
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
              titleKey: 'teams.hw.title',
              path: (route) =>
                `/teams/${String(route.params.teamId)}/homeworks/${String(route.params.homeworkId)}?tab=submissions`,
            },
          ],
        },
      },
      buildProblemContextRoutes({
        groupPath: ':teamId/homeworks/:homeworkId/problems/:problemId',
        problemName: 'team-homework-problem',
        submissionName: 'team-homework-problem-submission',
        solutionPrefix: 'team-homework',
        problemRoutePath: (route) =>
          `/teams/${String(route.params.teamId)}/homeworks/${String(route.params.homeworkId)}/problems/${String(route.params.problemId)}`,
        contextParents: [
          {
            titleKey: 'teams.detail.title',
            path: (route) => `/teams/${String(route.params.teamId)}`,
          },
          {
            titleKey: 'teams.hw.title',
            path: (route) =>
              `/teams/${String(route.params.teamId)}/homeworks/${String(route.params.homeworkId)}`,
          },
        ],
      }),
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
  // 旧前台 /codes 链接重定向到 /plaza；后端 API 前缀为 /api/v1/plaza
  { path: 'codes', redirect: '/plaza' },
  { path: 'codes/new', redirect: '/plaza/new' },
  { path: 'codes/:id/edit', redirect: (to) => `/plaza/${String(to.params.id)}/edit` },
  { path: 'codes/:id', redirect: (to) => `/plaza/${String(to.params.id)}` },
  {
    path: 'plaza',
    meta: { title: '广场', titleKey: 'nav.plaza', icon: 'Plaza' },
    // 进入广场 / 分享详情时提前预热语法高亮，避免代码块先以纯文本渲染
    beforeEnter: () => {
      void import('@/components/ui/code-block/highlighter')
        .then(({ preloadCodeHighlighting }) => preloadCodeHighlighting())
        .catch(() => {})
    },
    children: [
      {
        path: '',
        name: 'plaza',
        component: () => import('@/views/community/PlazaView.vue'),
        meta: {
          title: '广场',
          titleKey: 'nav.plaza',
          icon: 'Plaza',
        },
      },
      {
        path: 'new',
        name: 'plaza-post-new',
        component: () => import('@/views/community/PlazaPostEditorView.vue'),
        meta: {
          title: '分享代码',
          titleKey: 'plaza.createTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: { titleKey: 'nav.plaza', path: '/plaza' },
        },
      },
      {
        path: ':id',
        component: () => import('@/views/community/PlazaPostDetailLayout.vue'),
        meta: {
          hidden: true,
          contextPage: true,
        },
        children: [
          {
            path: '',
            name: 'plaza-post-detail',
            component: () => import('@/views/community/PlazaPostDetailView.vue'),
            meta: {
              title: '广场内容详情',
              titleKey: 'plaza.detailTitle',
              hidden: true,
              contextPage: true,
              breadcrumbParent: { titleKey: 'nav.plaza', path: '/plaza' },
            },
          },
          {
            path: 'edit',
            name: 'plaza-post-edit',
            component: () => import('@/views/community/PlazaPostEditorView.vue'),
            meta: {
              title: '编辑分享',
              titleKey: 'plaza.editTitle',
              requiresAuth: true,
              hidden: true,
              contextPage: true,
              breadcrumbParent: [
                {
                  titleKey: 'plaza.detailTitle',
                  path: (route) => `/plaza/${route.params.id}`,
                },
                { titleKey: 'nav.plaza', path: '/plaza' },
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
        // 预设题单创建（复用题单创建页，组织上下文走组织端点与组织候选源）
        path: ':orgId/sets/new',
        name: 'org-set-create',
        component: () => import('@/views/teams/TeamSetCreateView.vue'),
        meta: {
          title: '创建预设题单',
          titleKey: 'orgs.sets.create',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'orgs.detail.tabSets',
            path: (route) => `/orgs/${String(route.params.orgId)}?tab=sets`,
          },
        },
      },
      {
        // 预设题单编排（复用编排页，组织上下文走预设题单端点与候选源）
        path: ':orgId/sets/:setId/arrange',
        name: 'org-set-arrange',
        component: () => import('@/views/admin/AdminProblemSetDetailView.vue'),
        meta: {
          title: '编排预设题单题目',
          titleKey: 'problemSets.detail.arrangeTitle',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'orgs.detail.tabSets',
            path: (route) => `/orgs/${String(route.params.orgId)}?tab=sets`,
          },
        },
      },
      {
        // 预设题单详情（统一用后台题单详情页：左题单说明 + 右题目列表；只读可看题）
        path: ':orgId/sets/:setId',
        name: 'org-set-detail',
        component: () => import('@/views/admin/AdminProblemSetDetailView.vue'),
        meta: {
          title: '预设题单详情',
          titleKey: 'problemSets.detail.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'orgs.detail.tabSets',
            path: (route) => `/orgs/${String(route.params.orgId)}?tab=sets`,
          },
        },
      },
      {
        // 预设题单内题目预览（只读题面，复用后台提交查看的题目预览组件；面包屑回题单详情）
        path: ':orgId/sets/:setId/problems/:problemId/preview',
        name: 'org-set-problem-preview',
        component: () => import('@/views/problems/ProblemPreviewView.vue'),
        meta: {
          title: '题目预览',
          titleKey: 'problems.preview.title',
          requiresAuth: true,
          hidden: true,
          contextPage: true,
          breadcrumbParent: {
            titleKey: 'problemSets.detail.title',
            path: (route) =>
              `/orgs/${String(route.params.orgId)}/sets/${String(route.params.setId)}`,
          },
        },
      },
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
], frontContexts)
