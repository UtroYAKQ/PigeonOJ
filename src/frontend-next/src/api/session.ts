/** One authentication identity per running document. Never borrow a token
 * written by another tab: its open forms, routes and data belong to the old
 * identity. The production bootstrap binds this guard before mounting Vue. */
export const TOKEN_STORAGE_KEY = 'pigeonoj.token'

export class SessionChangedError extends Error {
  constructor() {
    super('Session changed')
    this.name = 'SessionChangedError'
  }
}

function storedToken(): string | undefined {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY) ?? ''
  } catch {
    return undefined
  }
}

export function readInitialToken(): string {
  return storedToken() ?? ''
}

interface Identity {
  token: string
  version: number
  signal?: AbortSignal
}

interface TabSession {
  token: string
  persistedToken: string | undefined
  version: number
  controller: AbortController
  invalidated: boolean
  onInvalidated: () => void
}

let tab: TabSession | undefined

function invalidate(session: TabSession) {
  if (session.invalidated) return
  session.invalidated = true
  session.controller.abort()
  session.onInvalidated()
}

/** Also checked synchronously at request and response boundaries. Storage
 * events are asynchronous, and inactive/frozen documents can miss the moment
 * when an identity changed. */
export function isSessionAvailable(): boolean {
  if (!tab) return true
  if (tab.invalidated) return false
  const stored = storedToken()
  if (stored !== undefined && stored !== tab.persistedToken) {
    invalidate(tab)
    return false
  }
  return true
}

/** Returns a teardown (used by tests and app disposal). */
export function bindTabSession(token: string, onInvalidated: () => void): () => void {
  const session: TabSession = {
    token, persistedToken: token, version: 0, controller: new AbortController(),
    invalidated: false, onInvalidated,
  }
  // When storage is blocked, the initial anonymous session is still usable.
  if (storedToken() === undefined) session.persistedToken = undefined
  tab = session
  const recheck = () => { if (tab === session) isSessionAvailable() }
  const storageChanged = (event: StorageEvent) => {
    if (event.key === TOKEN_STORAGE_KEY || event.key === null) {
      // Read actual localStorage, not potentially stale event.newValue.
      recheck()
    }
  }
  window.addEventListener('storage', storageChanged)
  window.addEventListener('pageshow', recheck)
  window.addEventListener('focus', recheck)
  document.addEventListener('visibilitychange', recheck)
  recheck()
  return () => {
    window.removeEventListener('storage', storageChanged)
    window.removeEventListener('pageshow', recheck)
    window.removeEventListener('focus', recheck)
    document.removeEventListener('visibilitychange', recheck)
    if (tab === session) {
      session.controller.abort()
      tab = undefined
    }
  }
}

export function captureSession(expectedToken?: string): Identity {
  if (!isSessionAvailable()) throw new SessionChangedError()
  const token = tab?.token ?? readInitialToken()
  if (expectedToken !== undefined && token !== expectedToken) throw new SessionChangedError()
  return { token, version: tab?.version ?? 0, signal: tab?.controller.signal }
}

export function isCurrentSession(identity: Identity): boolean {
  return isSessionAvailable() && !identity.signal?.aborted &&
    identity.token === (tab?.token ?? readInitialToken()) &&
    identity.version === (tab?.version ?? 0)
}

export function requireCurrentSession(identity: Identity): void {
  if (!isCurrentSession(identity)) throw new SessionChangedError()
}

/** All application token writes share this lock in browsers with Web Locks.
 * Re-check immediately before writing, not merely when a logout starts.
 * Storage failures preserve a usable in-memory identity. */
export async function commitSession(identity: Identity, token: string, apply: () => void): Promise<boolean> {
  const commit = () => {
    if (!isCurrentSession(identity)) return false
    try {
      if (token) localStorage.setItem(TOKEN_STORAGE_KEY, token)
      else localStorage.removeItem(TOKEN_STORAGE_KEY)
      if (tab) tab.persistedToken = token
    } catch {
      // The old persisted baseline is retained. We may continue in memory,
      // but a later observed external change must invalidate this document.
    }
    if (tab) {
      tab.controller.abort()
      tab.controller = new AbortController()
      tab.version += 1
      tab.token = token
    }
    apply()
    return true
  }
  return navigator.locks ? navigator.locks.request(TOKEN_STORAGE_KEY, commit) : commit()
}
