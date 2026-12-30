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

  it('fills the scoreboard width through problem tracks and preserves the original scroll minimum', () => {
    const count = ref(3)
    const tracks = useScoreboardTracks(count)
    const layout = () => tableLayout([
      { key: 'rank', width: tracks.value.rank },
      { key: 'user', width: tracks.value.contestName },
      { key: 'solved', width: tracks.value.solved },
      { key: 'metric', width: tracks.value.metric },
      ...Array.from({ length: count.value }, (_, i) => ({ key: `p${i}`, ...tracks.value.problem })),
    ], false, tracks.value.contestMinWidth)

    expect(layout().widths.slice(0, 4)).toEqual(['54px', '128px', '64px', '72px'])
    expect(layout().minWidth).toBe('522px')
    expect(layout().maxWidth).toBeUndefined()
    expect(new Set(layout().widths.slice(4)).size).toBe(1)
    expect(layout().widths[4]).toBe('calc((100cqi - 318px) * 0.3333333333333333)')
    count.value = 1
    expect(layout().minWidth).toBe('386px')
    expect(layout().widths[4]).toBeUndefined()
    expect(layout().maxWidth).toBeUndefined()
    count.value = 30
    expect(layout().minWidth).toBe('2358px')
    expect(layout().maxWidth).toBeUndefined()
    expect(new Set(layout().widths.slice(4)).size).toBe(1)
  })

  it('fills the width when a fixed participant identifier is present', () => {
    const tracks = useScoreboardTracks(3).value
    const layout = tableLayout([
      { key: 'rank', width: tracks.rank },
      { key: 'user', width: tracks.contestName },
      { key: 'identifier', ...tracks.identifier },
      { key: 'solved', width: tracks.solved },
      { key: 'metric', width: tracks.metric },
      ...Array.from({ length: 3 }, (_, i) => ({ key: String(i), ...tracks.problem })),
    ], false, '832px')
    expect(layout.maxWidth).toBeUndefined()
    expect(layout.minWidth).toBe('832px')
    expect(layout.widths.slice(0, 5)).toEqual(['54px', '128px', '155px', '64px', '72px'])
    expect(new Set(layout.widths.slice(5)).size).toBe(1)
    expect(layout.widths[5]).toBe('calc((100cqi - 473px) * 0.3333333333333333)')
  })

  it('retains compact score-only matrices for other teaching views', () => {
    const tracks = useScoreboardTracks(3).value
    const layout = tableLayout([
      { key: 'rank', width: tracks.rank },
      { key: 'user', ...tracks.name },
      { key: 'metric', width: tracks.metric },
      ...Array.from({ length: 3 }, (_, i) => ({ key: String(i), ...tracks.scoreOnly })),
    ])
    expect(layout.maxWidth).toBeDefined()
    expect(tracks.scoreOnly.maxWidth).toBe(128)
  })
})
