import { beforeEach, describe, expect, it, vi } from 'vitest'
import { contestInviteToken, rememberContestInvite, takeContestInvite } from './contest-invite'

beforeEach(() => {
  sessionStorage.clear()
  vi.restoreAllMocks()
})

describe('contest invitation continuation', () => {
  it('extracts the token from a single valid fragment value', () => {
    expect(contestInviteToken('#token=link_token-128')).toBe('link_token-128')
    expect(contestInviteToken('#missing=token')).toBeNull()
    expect(contestInviteToken('#token=first&token=second')).toBeNull()
    expect(contestInviteToken('#token=%20')).toBeNull()
  })

  it('only restores a token for its original contest, and only once', () => {
    expect(rememberContestInvite('a', 'sample')).toBe(true)
    expect(takeContestInvite('a')).toBe('sample')
    expect(takeContestInvite('a')).toBeNull()
    expect(rememberContestInvite('a', 'sample')).toBe(true)
    expect(takeContestInvite('b')).toBeNull()
    expect(takeContestInvite('a')).toBeNull()
  })

  it('rejects a stale continuation', () => {
    const now = vi.spyOn(Date, 'now').mockReturnValue(1)
    expect(rememberContestInvite('a', 'sample')).toBe(true)
    now.mockReturnValue(15 * 60 * 1000 + 1)
    expect(takeContestInvite('a')).toBeNull()
  })
})
