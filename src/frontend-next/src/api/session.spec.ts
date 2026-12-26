import { AxiosHeaders, type InternalAxiosRequestConfig } from 'axios'
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'

import { httpClient, request } from './http'
import {
  bindTabSession, captureSession, commitSession, isSessionAvailable, SessionChangedError,
  TOKEN_STORAGE_KEY,
} from './session'

const response = (config: InternalAxiosRequestConfig, data: unknown = null) => ({
  status: 200, statusText: 'OK', headers: new AxiosHeaders(), config,
  data: { code: 0, data, message: 'ok' },
})
let dispose: (() => void) | undefined
const reload = vi.fn()
const adapter = vi.fn(async (config: InternalAxiosRequestConfig) => response(config))
function activate(token: string) {
  localStorage.setItem(TOKEN_STORAGE_KEY, token)
  dispose = bindTabSession(token, reload)
}

beforeEach(() => {
  localStorage.clear()
  reload.mockClear()
  adapter.mockReset().mockImplementation(async (config) => response(config))
  httpClient.defaults.adapter = adapter
})
afterEach(() => { dispose?.(); dispose = undefined })

describe('document-bound authenticated identity', () => {
  it('blocks a stale POST before the storage event has arrived', async () => {
    activate('alice')
    localStorage.setItem(TOKEN_STORAGE_KEY, 'bob')
    await expect(request('/submissions', { method: 'POST', body: { code: 'Alice source' } }))
      .rejects.toBeInstanceOf(SessionChangedError)
    expect(adapter).not.toHaveBeenCalled()
    expect(reload).toHaveBeenCalledTimes(1)
    await expect(request('/users/me')).rejects.toBeInstanceOf(SessionChangedError)
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('uses latest snapshot for storage/remove/clear events, ignores same value', () => {
    activate('alice')
    window.dispatchEvent(new StorageEvent('storage', { key: TOKEN_STORAGE_KEY, newValue: 'old' }))
    expect(reload).not.toHaveBeenCalled()
    localStorage.clear()
    window.dispatchEvent(new StorageEvent('storage', { key: null }))
    expect(reload).toHaveBeenCalledTimes(1)
    expect(isSessionAvailable()).toBe(false)
  })

  it('rechecks a document returning from browser history', () => {
    activate('alice')
    localStorage.removeItem(TOKEN_STORAGE_KEY)
    window.dispatchEvent(new Event('pageshow'))
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('never sends a stale explicit Authorization token', async () => {
    activate('alice')
    await request('/users/me', { headers: { Authorization: 'Bearer alice' } })
    expect(adapter.mock.calls[0]?.[0].headers.get('Authorization')).toBe('Bearer alice')
    await expect(request('/users/me', { headers: { Authorization: 'Bearer bob' } }))
      .rejects.toBeInstanceOf(SessionChangedError)
    expect(adapter).toHaveBeenCalledTimes(1)
    expect(reload).not.toHaveBeenCalled()
  })

  it('discards in-flight data after another tab switches identity', async () => {
    activate('alice')
    let finish!: () => void
    adapter.mockImplementationOnce((config) => new Promise(resolve => {
      finish = () => resolve(response(config, 'old private data'))
    }))
    const result = request('/users/me')
    localStorage.setItem(TOKEN_STORAGE_KEY, 'bob')
    finish()
    await expect(result).rejects.toBeInstanceOf(SessionChangedError)
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('a delayed old logout cannot erase a newer account', async () => {
    activate('alice')
    const old = captureSession()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'bob')
    const apply = vi.fn()
    expect(await commitSession(old, '', apply)).toBe(false)
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('bob')
    expect(apply).not.toHaveBeenCalled()
  })

  it('local commit invalidates old requests without external reload', async () => {
    activate('alice')
    const old = captureSession()
    expect(await commitSession(old, '', vi.fn())).toBe(true)
    expect(old.signal?.aborted).toBe(true)
    expect(await commitSession(old, 'wrong result', vi.fn())).toBe(false)
    expect(await commitSession(captureSession(), 'bob', vi.fn())).toBe(true)
    await request('/users/me')
    expect(adapter.mock.calls[0]?.[0].headers.get('Authorization')).toBe('Bearer bob')
    expect(reload).not.toHaveBeenCalled()
  })

  it('preserves caller cancellation (private attachment loader)', async () => {
    activate('alice')
    const signal = new AbortController().signal
    await httpClient.get('/users/me', { signal })
    expect(adapter.mock.calls[0]?.[0].signal).toBe(signal)
  })
})
