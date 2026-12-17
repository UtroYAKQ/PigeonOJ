import { expect, it, vi } from 'vitest'

import { submissionClock } from './submissionClock'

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
