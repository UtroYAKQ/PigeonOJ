import { inject, provide, shallowReactive, watch, type InjectionKey } from 'vue'
import { useRoute, type RouteLocationNormalizedLoaded } from 'vue-router'
import { isNavigationTitleAncestor, navigationEntityKey } from './navigationCrumbs'

interface Registry {
  titles: ReadonlyMap<string, string>
  scope: () => string
  publish: (key: string, title: string | null, owner: symbol) => void
}
const registryKey: InjectionKey<Registry> = Symbol('navigation-crumb-titles')

function contextIdentity(route: RouteLocationNormalizedLoaded) {
  return JSON.stringify([
    route.params.orgId ?? route.query.org ?? '',
    route.query.scope ?? '',
    route.params.virtualId ?? route.query.virtual ?? '',
  ])
}

/** One registry per app layout; no user/global cross-session title cache. */
export function provideNavigationCrumbTitles(scope: () => string) {
  const route = useRoute()
  const titles = shallowReactive(new Map<string, string>())
  const owners = new Map<string, symbol>()
  function remove(key: string) {
    titles.delete(key)
    owners.delete(key)
  }
  watch(
    [scope, () => contextIdentity(route)],
    () => {
      titles.clear()
      owners.clear()
    },
    { flush: 'sync' },
  )
  watch(
    () => route.path,
    (path) => {
      for (const key of titles.keys()) if (!isNavigationTitleAncestor(key, path)) remove(key)
    },
    { flush: 'sync' },
  )
  const registry: Registry = {
    titles,
    scope,
    publish(key, value, owner) {
      if (value) {
        titles.set(key, value.trim())
        owners.set(key, owner)
      } else if (owners.get(key) === owner) remove(key)
    },
  }
  provide(registryKey, registry)
  return titles
}

/** Bind publication to the mounting route and account. The source must be a
 * title from a successful, already-authorized page response, not form input.
 */
export function useNavigationCrumbTitle(
  source: () => string | null | undefined,
  ancestor?: 'breadcrumb.contest' | 'breadcrumb.homework' | 'breadcrumb.problem' | 'breadcrumb.problemSet',
) {
  const registry = inject(registryKey, null)
  if (!registry) return
  const route = useRoute()
  const path = route.path
  const scope = registry.scope()
  const context = contextIdentity(route)
  const key = navigationEntityKey(route, ancestor)
  if (!key) return
  const owner = Symbol()
  watch(
    source,
    (value) => {
      if (route.path !== path || registry.scope() !== scope || contextIdentity(route) !== context)
        return
      registry.publish(key, value?.trim() || null, owner)
    },
    { immediate: true },
  )
}
