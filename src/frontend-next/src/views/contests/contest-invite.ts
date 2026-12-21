const PENDING_KEY = 'pigeonoj.contest-invite-pending'
const PENDING_TTL_MS = 15 * 60 * 1000

function validToken(token: unknown): token is string {
  return typeof token === 'string' && /^[A-Za-z0-9_-]{1,512}$/.test(token)
}

export function contestInviteToken(hash: string): string | null {
  const values = new URLSearchParams(hash.replace(/^#/, '')).getAll('token')
  return values.length === 1 && validToken(values[0]) ? values[0] : null
}

/** Keep the secret out of the login URL; store it only on explicit login action. */
export function rememberContestInvite(contestId: string, token: string): boolean {
  if (!validToken(token)) return false
  try {
    sessionStorage.setItem(PENDING_KEY, JSON.stringify({
      contestId,
      token,
      expiresAt: Date.now() + PENDING_TTL_MS,
    }))
    return true
  } catch {
    return false
  }
}

/** Consume before redeeming; no token persists after login completes. */
export function takeContestInvite(contestId: string): string | null {
  try {
    const raw = sessionStorage.getItem(PENDING_KEY)
    sessionStorage.removeItem(PENDING_KEY)
    if (!raw) return null
    const value = JSON.parse(raw) as { contestId?: string; token?: unknown; expiresAt?: number }
    return value.contestId === contestId &&
      typeof value.expiresAt === 'number' && value.expiresAt > Date.now() &&
      validToken(value.token) ? value.token : null
  } catch {
    return null
  }
}
