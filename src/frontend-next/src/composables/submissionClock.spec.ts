import { expect, it, vi } from 'vitest'

import { contestDetailRefreshDue, submissionClock } from './submissionClock'

it.each([-600_000, 600_000])('uses the server clock for boundary scheduling despite skew (%s)', (skew) => {
  const start = Date.parse('2026-12-17T00:00:00Z')
  const deadline = new Date(start + 5000).toISOString()
  let elapsed = 100
  const local = vi.spyOn(Date, 'now').mockReturnValue(start + skew)
  try {
    const clock = submissionClock(() => elapsed)
    clock.sync(new Date(start).toISOString())
    expect(clock.now()).toBe(start)
    local.mockReturnValue(start - skew)
    elapsed += 5000
    expect(clock.due(clock.now(), deadline)).toBe(true)
    expect(clock.due(clock.now(), deadline)).toBe(false)
    elapsed += 3000
    expect(clock.due(clock.now(), deadline)).toBe(true)
    clock.sync(deadline)
    expect(clock.due(clock.now(), deadline)).toBe(false)
  } finally {
    local.mockRestore()
  }
})

it('resamples registration capabilities only when an eligible viewer crosses the registration window', () => {
  const origin = Date.parse('2026-12-25T07:00:00Z')
  const at = (seconds: number) => new Date(origin + seconds * 1000).toISOString()
  const detail = { start_time: at(30), end_time: at(90), register_start_time: at(10), register_end_time: at(20), my_registration: null }
  let seconds = 0
  const clock = submissionClock(() => seconds * 1000)
  clock.sync(at(0))
  const due = (loggedIn = true, registered = false) => contestDetailRefreshDue(clock, clock.now(), {
    ...detail, my_registration: registered ? 'registered' : null,
  }, loggedIn)
  seconds = 9
  expect(due()).toBe(false)
  seconds = 10
  expect(due(false)).toBe(false)
  expect(due(true, true)).toBe(false)
  expect(due()).toBe(true)
  expect(due()).toBe(false)
  clock.sync(at(10))
  seconds = 20
  expect(due()).toBe(false)
  seconds = 20.001
  expect(due()).toBe(true)
  clock.sync(at(20.001))
  seconds = 30
  expect(due(true, true)).toBe(true)
})
