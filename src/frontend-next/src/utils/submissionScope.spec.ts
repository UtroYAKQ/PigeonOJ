import { expect, it } from 'vitest'
import { submissionScope } from './submissionScope'

it('accepts only explicit server grants', () => {
  for (const scope of ['denied', 'own', 'all'] as const) {
    expect(submissionScope({ submissions_scope: scope })).toBe(scope)
  }
  expect(submissionScope(JSON.parse('{}'))).toBe('denied')
  expect(submissionScope(JSON.parse('{"submissions_scope":"invalid"}'))).toBe('denied')
})
