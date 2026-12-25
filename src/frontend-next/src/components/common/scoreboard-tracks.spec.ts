import { ref } from 'vue'
import { describe, expect, it } from 'vitest'

import { useScoreboardTracks } from './scoreboard-tracks'
import { tableLayout } from './table-layout'

describe('scoreboard tracks', () => {
  it.each([false, true])('fills metadata-only standings (identifier=%s)', (identifier) => {
    const tracks = useScoreboardTracks(0).value
    const layout = tableLayout([
      { key: 'rank', width: tracks.rank },
      { key: 'user', ...tracks.name },
      ...(identifier ? [{ key: 'identifier', ...tracks.identifier }] : []),
      { key: 'solved', width: tracks.solved },
      { key: 'metric', width: tracks.metric },
    ], false, identifier ? '580px' : tracks.metadataMinWidth)
    expect(layout.maxWidth).toBeUndefined()
    expect(layout.widths[0]).toBe('54px')
    expect(layout.widths.slice(-2)).toEqual(['64px', '72px'])
    if (identifier) {
      expect(layout.widths[1]).toMatch(/^calc\(/)
      expect(layout.widths[2]).toMatch(/^calc\(/)
    } else {
      expect(layout.widths[1]).toBeUndefined()
      expect(parseFloat(layout.minWidth)).toBe(tracks.name.minWidth + 54 + 64 + 72)
    }
  })

  it('keeps compact problem matrices and their horizontal-scroll minimum when data arrives', () => {
    const count = ref(0)
    const tracks = useScoreboardTracks(count)
    const layout = () => tableLayout([
      { key: 'rank', width: tracks.value.rank },
      { key: 'user', ...tracks.value.name },
      { key: 'identifier', ...tracks.value.identifier },
      { key: 'solved', width: tracks.value.solved },
      { key: 'metric', width: tracks.value.metric },
      ...Array.from({ length: count.value }, (_, i) => ({ key: `p${i}`, ...tracks.value.problem })),
    ])
    expect(layout().maxWidth).toBeUndefined()
    count.value = 3
    expect(layout().maxWidth).toBe('1037px')
    expect(layout().widths[2]).toBe('155px')
    count.value = 30
    expect(parseFloat(layout().minWidth)).toBeGreaterThan(2000)
    expect(new Set(layout().widths.slice(5)).size).toBe(1)
    count.value = 0
    expect(layout().maxWidth).toBeUndefined()
  })
})
