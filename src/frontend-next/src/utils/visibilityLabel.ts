/** 题单可见性 → i18n key / 标签类型（全站 public/private，团队 team_visible，组织 org_visible）。 */

const SET_VISIBILITY_KEYS = new Set(['public', 'private', 'team_visible', 'org_visible'])

export function problemSetVisibilityKey(visibility: string): string {
  const value = SET_VISIBILITY_KEYS.has(visibility) ? visibility : 'private'
  return `problemSets.visibility.${value}`
}

export function problemSetVisibilityTagType(
  visibility: string,
): 'info' | 'primary' | 'warning' | 'error' | 'default' {
  if (visibility === 'org_visible') return 'primary'
  if (visibility === 'public' || visibility === 'team_visible') return 'info'
  return 'error'
}
