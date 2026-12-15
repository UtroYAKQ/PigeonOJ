import type { RouteLocationNormalizedLoaded } from 'vue-router'

type Location = Pick<RouteLocationNormalizedLoaded, 'path' | 'meta'>

/** 取已编码的实际路径段，不拼接当前资源路径，也不携带列表筛选或 tab。 */
export function contextRoot(route: Location): string {
  const context = route.meta.context
  return context ? route.path.split('/').slice(0, context.split('/').length).join('/') : ''
}

export function activeMenu(route: Location, keys: readonly string[]): string {
  const explicit = route.meta.activeMenu
  if (explicit && keys.includes(explicit)) return explicit
  let best = ''
  for (const key of keys) {
    if (key.length > best.length && (route.path === key || route.path.startsWith(key + '/')))
      best = key
  }
  return best || route.path
}

/** 管理模块自身的详情沿用原入口，避免 /admin/users/users 或 /admin/plaza/plaza。 */
function relatedPath(root: string, collection: string, id: string): string {
  const base = root === `/admin/${collection}` ? root : `${root}/${collection}`
  return `${base}/${encodeURIComponent(id)}`
}

export function profilePath(route: Location, id: string): string {
  const root = contextRoot(route) || (route.path.startsWith('/admin/') ? '/admin' : '')
  return relatedPath(root, 'users', id)
}

export function profileSolutionPath(route: Location, problemId: string, id: string): string {
  const root = contextRoot(route)
  const base = !root || root === '/problems' ? `/problems/${encodeURIComponent(problemId)}` : root
  return relatedPath(base, 'solutions', id)
}

export function postPath(route: Location, id: string): string {
  const root = contextRoot(route)
  if (!root || root === '/plaza') return `/plaza/${encodeURIComponent(id)}`
  return relatedPath(root, root.startsWith('/admin/') ? 'plaza' : 'posts', id)
}

export function postFallback(route: Location): string {
  const root = contextRoot(route)
  if (root === '/user') return '/user/posts'
  if (root === '/problems') return '/problems/list'
  return root || '/plaza'
}
