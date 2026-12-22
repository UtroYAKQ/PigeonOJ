import { describe, expect, it } from 'vitest'
import { buildQuery } from './query'

describe('buildQuery', () => {
  it('serializes selected tag names as repeated parameters, not comma-joined strings', () => {
    const query = new URLSearchParams(buildQuery({ tag: ['图论', 'A,B'], page: 1 }))
    expect(query.getAll('tag')).toEqual(['图论', 'A,B'])
    expect(query.get('page')).toBe('1')
    expect(buildQuery({ tag: [] })).toBe('')
    expect(buildQuery({ tag: '图论' })).toBe('?tag=%E5%9B%BE%E8%AE%BA')
  })
})
