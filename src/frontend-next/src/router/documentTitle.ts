import type { RouteLocationNormalizedLoaded } from 'vue-router'
import { navigationEntities } from './navigationCrumbs'

type Meta = { titleKey?: string; title?: string }
type Translate = (key: string) => string
type Resolver = (route: RouteLocationNormalizedLoaded) => string | undefined

/** The currently mounted app layout owns the title source, not a global title cache. */
let activeResolver: Resolver | undefined

export function registerDocumentTitleResolver(resolve: Resolver) {
  activeResolver = resolve
  return () => {
    if (activeResolver === resolve) activeResolver = undefined
  }
}

/** Only the actual current entity may replace a generic detail-page title. */
export function resolveEntityDocumentTitle(
  route: RouteLocationNormalizedLoaded,
  titles: ReadonlyMap<string, string>,
): string | undefined {
  const entity = navigationEntities(route).at(-1)
  return entity?.terminal ? titles.get(entity.key)?.trim() || undefined : undefined
}

export function applyDocumentTitle(meta: Meta, siteName: string, t: Translate, title?: string) {
  if (meta.titleKey === 'nav.home') {
    document.title = `${siteName} - ${t('home.pageTitle')}`
    return
  }
  const label = title || (meta.titleKey ? t(meta.titleKey) : meta.title)
  document.title = label ? `${label} · ${siteName}` : siteName
}

export function applyRouteDocumentTitle(
  route: RouteLocationNormalizedLoaded,
  siteName: string,
  t: Translate,
) {
  applyDocumentTitle(route.meta, siteName, t, activeResolver?.(route))
}
