import { describe, expect, it } from 'vitest'

import AdminPlazaPostContent from './AdminPlazaPostContent.vue'
import AdminSolutionContent from './AdminSolutionContent.vue'

interface BooleanPropOptions {
  default?: boolean
}

function propDefault(component: unknown, name: string): boolean | undefined {
  const options = (component as { props?: Record<string, BooleanPropOptions> }).props
  return options?.[name]?.default
}

describe('admin community content components', () => {
  it('AdminPlazaPostContent keeps comments visible by default', () => {
    // Boolean prop 未显式给默认值时 Vue 会当作 false，评论区会被整块隐藏
    expect(propDefault(AdminPlazaPostContent, 'showComments')).toBe(true)
  })

  it('AdminSolutionContent keeps comments visible by default', () => {
    expect(propDefault(AdminSolutionContent, 'showComments')).toBe(true)
  })
})