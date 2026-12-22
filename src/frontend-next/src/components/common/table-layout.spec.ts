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
