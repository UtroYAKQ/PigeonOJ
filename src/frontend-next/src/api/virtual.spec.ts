import { describe, expect, it, vi } from 'vitest'
import { apiRequest } from './http'
import {
  adminVirtualDetail,
  adminVirtualSessions,
  adminVirtualSubmissions,
  duration,
  virtualApi,
  virtualHistory,
  virtualLocation,
} from './virtual'

vi.mock('./http', () => ({ apiRequest: vi.fn() }))

describe('virtual contests', () => {
  it('uses the admin session scope for filtered lists, boards and submissions', () => {
    const root = '/admin/virtual-sessions'
    adminVirtualSessions({ page: 2, page_size: 20, status: 'running', contest_type: 'team' })
    adminVirtualDetail('room')
    adminVirtualSubmissions('room', { page: 1, problem_id: 'p', status: 'accepted' })
    expect(apiRequest).toHaveBeenCalledWith(
      'GET',
      root + '?page=2&page_size=20&status=running&contest_type=team',
    )
    expect(apiRequest).toHaveBeenCalledWith('GET', root + '/room')
    expect(apiRequest).toHaveBeenCalledWith(
      'GET',
      root + '/room/submissions?page=1&problem_id=p&status=accepted',
    )
  })

  it('keeps submission, problem and result requests in the selected attempt', () => {
    const api = virtualApi('contest', 'attempt')
    const root = '/contests/contest/virtual-sessions/attempt'
    const body = { code: '', language: 'cpp17' }
    api.problem('problem')
    api.submit('problem', body)
    api.result('record')
    api.join()
    expect(apiRequest).toHaveBeenCalledWith('GET', root + '/problems/problem')
    expect(apiRequest).toHaveBeenCalledWith('POST', root + '/problems/problem/submissions', body)
    expect(apiRequest).toHaveBeenCalledWith('GET', root + '/submissions/record')
    expect(apiRequest).toHaveBeenCalledWith('POST', root + '/join')
  })

  it('uses the server clock by default and converts a local appointment to UTC', () => {
    const api = virtualApi('c')
    api.start()
    api.start(Date.parse('2026-12-18T19:30:00+08:00'))
    expect(apiRequest).toHaveBeenCalledWith('POST', '/contests/c/virtual-sessions', {})
    expect(apiRequest).toHaveBeenCalledWith('POST', '/contests/c/virtual-sessions', {
      start_time: '2026-12-18T11:30:00.000Z',
    })
  })

  it('shares the original public or team contest with only the room parameter', () => {
    const location = { id: 'room', contest_id: 'contest', team_id: null }
    expect(virtualLocation(location)).toEqual({
      path: '/contests/contest',
      query: { virtual: 'room' },
    })
    expect(virtualLocation({ ...location, team_id: 't' })).toEqual({
      path: '/teams/t/contests/contest',
      query: { virtual: 'room' },
    })
    virtualApi('contest', 'room').state('history')
    expect(apiRequest).toHaveBeenCalledWith(
      'GET',
      '/contests/contest/virtual-sessions/room?board=history',
    )
  })

  it('can omit unneeded virtual board or record payloads independently', () => {
    const api = virtualApi('contest', 'room')
    const path = '/contests/contest/virtual-sessions/room'
    api.state(undefined, { includeBoard: false, includeRecords: false })
    api.state('history', { includeBoard: true, includeRecords: false })
    api.state(undefined, { includeBoard: false, includeRecords: true })
    expect(apiRequest).toHaveBeenCalledWith('GET', path + '?include_board=false&include_records=false')
    expect(apiRequest).toHaveBeenCalledWith('GET', path + '?board=history&include_records=false')
    expect(apiRequest).toHaveBeenCalledWith('GET', path + '?include_board=false')
  })

  it('queries personal history separately from registration', () => {
    virtualHistory({ page: 2, size: 20, keyword: 'abc' })
    expect(apiRequest).toHaveBeenCalledWith(
      'GET',
      '/contests/me/virtual-sessions?page=2&size=20&keyword=abc',
    )
  })

  it('clamps expired time and supports contests longer than a day', () => {
    expect(duration(-1000)).toBe('00:00:00')
    expect(duration(90061000)).toBe('25:01:01')
  })
})
