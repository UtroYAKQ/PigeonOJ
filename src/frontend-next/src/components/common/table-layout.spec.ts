import { describe, expect, it } from 'vitest'
import { tableLayout } from './table-layout'

describe('tableLayout', () => {
  it('reserves each flexible minimum after subtracting fixed data and selection', () => {
    const layout = tableLayout([
      { key: 'title', minWidth: 300 }, { key: 'team', minWidth: 150 },
      { key: 'owner', minWidth: 150 }, { key: 'time', width: '160px' },
    ], true)
    expect(layout.minWidth).toBe('800px')
    expect(layout.widths).toEqual([
      'calc((100cqi - 200px) * 0.5)', 'calc((100cqi - 200px) * 0.25)',
      'calc((100cqi - 200px) * 0.25)', '160px',
    ])
  })

  it('returns spare space to the sole text column when optional columns are hidden', () => {
    expect(tableLayout([{ key: 'title', minWidth: 320 }, { key: 'count', width: '72px' }]).widths)
      .toEqual([undefined, '72px'])
  })
})

it('caps the name track and redistributes its spare space equally across scoreboard problems', () => {
  const layout = tableLayout([
    { key: 'rank', width: '54px' }, { key: 'user', minWidth: 170, maxWidth: 248 },
    ...Array.from({ length: 10 }, (_, i) => ({ key: String(i), minWidth: 68 })),
  ])
  expect(layout.minWidth).toBe('904px')
  expect(layout.widths[0]).toBe('54px')
  expect(layout.widths[1]).toMatch(/^min\(248px,/)
  expect(new Set(layout.widths.slice(2)).size).toBe(1)
  expect(layout.widths[2]).toContain('calc((100cqi - 302px) * 0.1)')
})

it('keeps a short scoreboard compact on wide monitors and shares identical breakpoints', () => {
  const layout = tableLayout([
    { key: 'rank', width: '54px' }, { key: 'user', minWidth: 172, maxWidth: 248 },
    ...Array.from({ length: 3 }, (_, i) => ({ key: String(i), minWidth: 68, maxWidth: 148 })),
  ])
  expect(layout.minWidth).toBe('430px')
  expect(layout.maxWidth).toBe('746px')
  expect(layout.widths[2]?.match(/calc\(/g)).toHaveLength(2)
})
