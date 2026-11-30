import { describe, expect, it } from 'vitest'

import { createContestBasicForm, validateContestTimes } from './contest-form'

function hoursFromNow(hours: number): number {
  return Date.now() + hours * 60 * 60 * 1000
}

function makeForm(overrides: Partial<ReturnType<typeof createContestBasicForm>> = {}) {
  return {
    ...createContestBasicForm(),
    start: hoursFromNow(1),
    end: hoursFromNow(3),
    regStart: hoursFromNow(0),
    regEnd: hoursFromNow(2),
    ...overrides,
  }
}

describe('validateContestTimes', () => {
  it('accepts a valid window', () => {
    expect(validateContestTimes(makeForm(), { checkFreeze: true })).toBeNull()
  })

  it('requires all four time points', () => {
    expect(validateContestTimes(makeForm({ regStart: null }))).toBe('contests.wizard.needTimes')
    expect(validateContestTimes(makeForm({ regEnd: null }))).toBe('contests.wizard.needTimes')
  })

  it('rejects start not before end', () => {
    expect(validateContestTimes(makeForm({ start: hoursFromNow(3), end: hoursFromNow(2) }))).toBe(
      'contests.wizard.timeRangeInvalid',
    )
  })

  it('rejects registration start after registration end', () => {
    expect(validateContestTimes(makeForm({ regStart: hoursFromNow(2.5) }))).toBe(
      'contests.wizard.regRangeInvalid',
    )
  })

  it('allows registration start equal to registration end', () => {
    const at = hoursFromNow(1.5)
    expect(validateContestTimes(makeForm({ regStart: at, regEnd: at }))).toBeNull()
  })

  it('rejects registration end after contest end', () => {
    expect(validateContestTimes(makeForm({ regEnd: hoursFromNow(4) }))).toBe(
      'contests.wizard.regEndAfterEnd',
    )
  })

  it('only checks freeze time when asked', () => {
    const form = makeForm({ freezeAt: hoursFromNow(4) })
    expect(validateContestTimes(form, { checkFreeze: false })).toBeNull()
    expect(validateContestTimes(form, { checkFreeze: true })).toBe(
      'contests.wizard.freezeRangeInvalid',
    )
  })

  it('allows freeze time equal to contest end', () => {
    expect(
      validateContestTimes(makeForm({ freezeAt: hoursFromNow(3) }), { checkFreeze: true }),
    ).toBeNull()
  })
})