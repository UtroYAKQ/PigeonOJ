import type { RouteLocationNormalizedLoaded } from 'vue-router'
import { virtualContestViewPath } from './virtualContestNavigation'

export interface NavigationCrumb {
  label: string
  to?: string
  key: string
}
type Route = Pick<RouteLocationNormalizedLoaded, 'path' | 'query' | 'meta' | 'params' | 'matched'>
type Translate = (key: string) => string
interface Entity {
  path: string
  key: string
  fallback: string
  to?: string
  /** A preview/administrative action has a separate final crumb. */
  terminal?: boolean
}
type TitleLookup = (key: string) => string | undefined

const rootLabels: Record<string, string> = {
  '/problems': 'nav.problems',
  '/problem-sets': 'nav.problemSets',
  '/contests': 'nav.contests',
  '/teams': 'nav.teams',
  '/orgs': 'nav.orgs',
  '/user': 'nav.userCenter',
  '/plaza': 'nav.plaza',
  '/inbox': 'inbox.title',
  '/admin/problems': 'nav.problemsManage',
  '/admin/problem-sets': 'nav.problemSetsManage',
  '/admin/contests': 'nav.contestsManage',
  '/admin/virtual-sessions': 'contests.virtual.title',
  '/admin/homeworks': 'nav.homeworksManage',
  '/admin/teams': 'nav.teamsManage',
  '/admin/orgs': 'nav.orgsManage',
  '/admin/solutions': 'nav.solutionsManage',
  '/admin/plaza': 'nav.plazaManage',
  '/admin/users': 'nav.users',
  '/admin/home': 'nav.homeConfig',
  '/admin/online': 'nav.onlineUsers',
  '/admin/submissions': 'nav.submissionsManage',
  '/admin/configs': 'nav.configs',
  '/admin/logs': 'nav.logs',
  '/admin/resources': 'nav.resources',
  '/admin/sandbox': 'nav.sandbox',
  '/admin/server-status': 'nav.serverStatus',
  '/admin/announcements': 'inbox.system',
  '/admin/reports': 'nav.reports',
  '/admin/tags': 'nav.tags',
}
const rootTargets: Record<string, string> = {
  '/problems': '/problems/list',
  '/problem-sets': '/problem-sets/list',
  '/contests': '/contests/list',
  '/teams': '/teams/mine',
  '/orgs': '/orgs/mine',
}
const personalLabels: Record<string, string> = {
  submissions: 'userStats.recentSubmissions',
  solutions: 'userProfile.mySolutions',
  posts: 'userProfile.myPosts',
  contests: 'userHome.contests',
  social: 'user.social',
  profile: 'user.account',
  'wrong-book': 'wrongBook.title',
  sessions: 'user.sessions',
  problems: 'userStats.recentSubmissions',
}

/** Entity ancestry is semantic, not a split of arbitrary URL segments.
 * Match only route shapes declared by the application, never display parameters.
 */
export function navigationEntities(route: Route): Entity[] {
  const path = route.path.replace(/\/$/, '') || '/'
  const entities: Entity[] = []
  function add(base: string, fallback: string, to: string | null = base, terminal = base === path) {
    if (/(?:^|\/)(?:users|posts|solutions|plaza|list|mine|new|create|invites)$/.test(base)) return
    if (!entities.some((item) => item.key === base))
      entities.push({ path: base, key: base, fallback, to: to ?? undefined, terminal })
  }
  const inAdmin = path.startsWith('/admin/')
  const personContest = path.match(/^\/user\/contests\/(?:public\/[^/]+|team\/[^/]+\/[^/]+)/)?.[0]
  const team = !personContest && path.match(/^\/(?:admin\/)?teams\/([^/]+)/)
  const org = path.match(/^\/(?:admin\/)?orgs\/([^/]+)/)
  if (team && !['mine', 'invites'].includes(team[1])) {
    const rest = path.slice(team[0].length)
    const tab = rest.startsWith('/contests/')
      ? 'contests'
      : rest.startsWith('/sets/')
        ? 'sets'
        : rest.startsWith('/homeworks/')
          ? 'homework'
          : rest.startsWith('/problems/')
            ? 'problems'
            : ''
    add(team[0], 'breadcrumb.team', team[0] + (!inAdmin && tab ? '?tab=' + tab : ''))
  }
  if (org && org[1] !== 'mine') {
    const rest = path.slice(org[0].length)
    const tab = rest.startsWith('/sets/') ? 'sets' : rest.startsWith('/problems/') ? 'problems' : ''
    add(org[0], 'breadcrumb.organization', org[0] + (!inAdmin && tab ? '?tab=' + tab : ''))
  }

  const contest =
    personContest ||
    path.match(/^\/(?:admin\/)?contests\/([^/]+)/)?.[0] ||
    path.match(/^\/teams\/[^/]+\/contests\/[^/]+/)?.[0]
  if (contest && !/\/(?:list|create|new)$/.test(contest)) {
    const rest = path.slice(contest.length)
    const manage = inAdmin || /^\/(?:tools|board|edit)(?:\/|$)/.test(rest)
    const virtual = route.params.virtualId ?? route.query.virtual
    const hasVirtual = typeof virtual === 'string' && virtual.length > 0
    let to = contest
    if (manage) {
      to += '/tools'
      if (rest.startsWith('/edit/problems')) to += '?tab=problems'
      else if (rest.startsWith('/submissions/')) to += '?tab=submissions'
    } else if (hasVirtual) {
      to = virtualContestViewPath(
        contest,
        virtual,
        rest.includes('/submissions/') && !rest.includes('/problems/') ? 'submissions' : 'problems',
      )
    } else if (rest.includes('/problems/')) to += '?tab=problems'
    else if (rest.startsWith('/submissions/')) to += '?tab=submissions'
    add(contest, 'breadcrumb.contest', to, !rest || rest === '/tools')
  }

  const set =
    path.match(/^\/(?:admin\/)?problem-sets\/([^/]+)/)?.[0] ||
    path.match(/^\/(?:teams|orgs)\/[^/]+\/sets\/[^/]+/)?.[0]
  if (set && !/\/(?:list|new)$/.test(set)) {
    const rest = path.slice(set.length)
    const query = new URLSearchParams()
    if (rest.startsWith('/submissions/')) query.set('tab', 'submissions')
    if (typeof route.query.org === 'string') query.set('org', route.query.org)
    add(set, 'breadcrumb.problemSet', set + (query.size ? '?' + query : ''))
  }
  const homework =
    path.match(/^\/admin\/homeworks\/[^/]+/)?.[0] ||
    path.match(/^\/teams\/[^/]+\/homeworks\/[^/]+/)?.[0]
  if (homework && !homework.endsWith('/new')) {
    const rest = path.slice(homework.length)
    add(
      homework,
      'breadcrumb.homework',
      homework +
        (rest.startsWith('/submissions/')
          ? '?tab=submissions'
          : rest.startsWith('/problems/')
            ? '?tab=problems'
            : ''),
    )
  }
  const session = path.match(/^\/admin\/virtual-sessions\/[^/]+/)?.[0]
  if (session) add(session, 'breadcrumb.virtualSession')

  // Do not turn a historical submission into a problem link. Only URLs that
  // already live in a problem workbench may carry a problem ancestor.
  const problem = path.match(
    /^(?:\/(?:admin\/)?problems\/[^/]+|\/user\/wrong-book\/[^/]+|\/(?:user|admin|teams|orgs|contests|problem-sets)\/.+?\/problems\/[^/]+|\/user\/problems\/[^/]+)/,
  )?.[0]
  if (
    problem &&
    !/\/(?:list|new)$/.test(problem) &&
    !/^\/admin\/submissions\/problems\/[^/]+\/submissions\//.test(path)
  ) {
    const rest = path.slice(problem.length)
    const adminProblem =
      problem.startsWith('/admin/problems/') || /^\/orgs\/[^/]+\/problems\//.test(problem)
    const preview = rest === '/preview'
    const managedEdit = rest.startsWith('/edit/')
    // A management preview or a submission viewing context does not imply the
    // right to edit or practice the underlying problem.
    const to = managedEdit ? problem + '/edit/statement' : preview || inAdmin ? null : problem
    add(problem, 'breadcrumb.problem', to, !rest)
    if (adminProblem && rest === '/submissions') entities.at(-1)!.to = undefined
  }

  if (!problem || !path.startsWith(problem + '/solutions')) {
    const related = path.match(/^(.*?\/(users|posts|solutions)\/[^/]+)(?:\/edit)?$/)
    if (related && !related[1].endsWith('/new')) {
      const kind = related[2]
      const fallback =
        kind === 'users'
          ? 'breadcrumb.user'
          : kind === 'posts'
            ? 'breadcrumb.post'
            : 'breadcrumb.solution'
      add(related[1], fallback)
    }
  } else {
    const solution = path.match(/^(.*\/solutions\/[^/]+)(?:\/edit)?$/)?.[1]
    if (solution && !solution.endsWith('/new')) add(solution, 'breadcrumb.solution')
  }
  const post = path.match(/^\/(?:admin\/)?plaza\/[^/]+/)?.[0]
  if (post && !post.endsWith('/new')) add(post, 'breadcrumb.post')
  return entities
}

/** The current page may publish an authorized entity title, not an arbitrary route key. */
export function navigationEntityKey(
  route: Route,
  ancestor?: 'breadcrumb.contest' | 'breadcrumb.homework' | 'breadcrumb.problem' | 'breadcrumb.problemSet',
): string | undefined {
  const entities = navigationEntities(route)
  if (ancestor) return entities.find((item) => item.fallback === ancestor)?.key
  const entity = entities.at(-1)
  if (!entity) return undefined
  const suffix = route.path.slice(entity.path.length)
  // Submissions and collection pages never publish a title for an ancestor.
  if (suffix.includes('/submissions') || suffix === '/solutions' || suffix === '/solutions/new')
    return undefined
  return entity.key
}

function leafTitle(route: Route): string | undefined {
  const key = route.matched.at(-1)?.meta.titleKey ?? route.meta.titleKey
  return typeof key === 'string' ? key : undefined
}

/** Navigation breadcrumbs preserve domain and real destinations, independently
 * of the page/browser title metadata. Parent URLs come from known routes;
 * raw parameters are never displayed as labels.
 */
export function buildNavigationCrumbs(
  route: Route,
  t: Translate,
  resolveTitle: TitleLookup = () => undefined,
): NavigationCrumb[] {
  const path = route.path.replace(/\/$/, '') || '/'
  if (path === '/') return []
  const segments = path.split('/')
  const root = segments[1] === 'admin' ? '/' + segments.slice(1, 3).join('/') : '/' + segments[1]
  const items: NavigationCrumb[] = []
  const keys = new Set<string>()
  function push(key: string, label: string, to?: string) {
    if (keys.has(key)) return
    keys.add(key)
    items.push({ key, label, to })
  }
  if (rootLabels[root]) push(root, t(rootLabels[root]), rootTargets[root] || root)
  if (root === '/user' && personalLabels[segments[2]]) {
    const userSection = segments[2] === 'problems' ? 'submissions' : segments[2]
    push('/user/' + userSection, t(personalLabels[segments[2]]), '/user/' + userSection)
  }

  const entities = navigationEntities(route)
  for (const entity of entities) {
    if (
      entity.fallback === 'breadcrumb.solution' &&
      /\/problems\/[^/]+\/solutions\//.test(entity.path)
    ) {
      const solutions = entity.path.slice(0, entity.path.lastIndexOf('/'))
      push(solutions, t('problems.solutions.title'), solutions)
    }
    const title = resolveTitle(entity.key)
    let label = title?.trim() || t(entity.fallback)
    if (
      entity.fallback === 'breadcrumb.contest' &&
      (route.params.virtualId || route.query.virtual)
    ) {
      label += ' · ' + t('contests.virtual.title')
    }
    push(entity.key, label, entity.to)
  }

  const last = entities.at(-1)
  const action = leafTitle(route)
  // Keep genuine collection/action parents (e.g. a problem's submissions list,
  // contest arrangement), not generic detail names already replaced by entities.
  const parents = route.matched.at(-1)?.meta.breadcrumbParent
  for (const parent of parents ? (Array.isArray(parents) ? parents : [parents]) : []) {
    if (
      ![
        'problems.submissionsManage.title',
        'contests.wizard.arrange',
        'problems.verify.title',
      ].includes(parent.titleKey)
    )
      continue
    const to =
      typeof parent.path === 'function'
        ? parent.path(route as RouteLocationNormalizedLoaded)
        : parent.path
    if (to && !to.includes(':')) {
      if (parent.titleKey === 'contests.wizard.arrange') {
        const preview = items.findIndex(
          (item) => item.key === last?.key && last?.fallback === 'breadcrumb.problem',
        )
        if (preview !== -1) {
          items.splice(preview, 0, { key: to, label: t(parent.titleKey), to })
          keys.add(to)
          continue
        }
      }
      push(to, t(parent.titleKey), to)
    }
  }
  if (!last?.terminal && action) {
    const isRoot =
      path === root ||
      Object.values(rootTargets).includes(path) ||
      (root === '/user' && path === '/user/' + segments[2] && !!personalLabels[segments[2]])
    if (!isRoot) push('current:' + path, t(action))
  }
  if (!items.length && action) push('current:' + path, t(action))
  if (items.length) items.at(-1)!.to = undefined
  return items
}

/** A name may be retained only while its resource remains in the same route ancestry. */
export function isNavigationTitleAncestor(key: string, path: string) {
  return key === path || path.startsWith(key + '/')
}
