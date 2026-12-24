import { describe, expect, it } from 'vitest'

import { problemSetVisibilityKey, problemSetVisibilityTone } from './visibilityLabel'

describe('problemSetVisibilityKey', () => {
  it('maps known visibilities to nested i18n keys', () => {
    expect(problemSetVisibilityKey('public')).toBe('problemSets.visibility.public')
    expect(problemSetVisibilityKey('private')).toBe('problemSets.visibility.private')
    expect(problemSetVisibilityKey('team_visible')).toBe('problemSets.visibility.team_visible')
    expect(problemSetVisibilityKey('org_visible')).toBe('problemSets.visibility.org_visible')
  })

  it('falls back to private for unknown values', () => {
    expect(problemSetVisibilityKey('team')).toBe('problemSets.visibility.private')
    expect(problemSetVisibilityKey('')).toBe('problemSets.visibility.private')
  })
})

describe('problemSetVisibilityTone', () => {
  it('uses info for public / team-visible, primary for organization, danger otherwise', () => {
    expect(problemSetVisibilityTone('public')).toBe('info')
    expect(problemSetVisibilityTone('team_visible')).toBe('info')
    expect(problemSetVisibilityTone('org_visible')).toBe('primary')
    expect(problemSetVisibilityTone('private')).toBe('danger')
  })
})
