import type { AppTableColumn } from './table-types'

const DEFAULT_TABLE_MIN = 640
const DEFAULT_FLEX_MIN = 160
const SELECT_WIDTH = 40

/**
 * Fixed-width metadata never competes for spare space with text. Flexible tracks
 * share what remains in proportion to their readable minimum, not their contents:
 * sorting, loading or changing page therefore never makes a column jump.
 */
export function tableLayout(
  columns: readonly AppTableColumn[],
  selectable = false,
  minWidth?: string,
) {
  const widths = columns.map(({ width }) =>
    width && !/fr\b|minmax/.test(width) ? width : undefined,
  )
  let fixed = selectable ? SELECT_WIDTH : 0
  let flexible = 0
  let flexCount = 0
  let measurable = true
  widths.forEach((width, i) => {
    if (!width) {
      flexible += columns[i]!.minWidth ?? DEFAULT_FLEX_MIN
      flexCount++
    } else if (/^\d+(?:\.\d+)?px$/.test(width)) {
      fixed += parseFloat(width)
    } else {
      measurable = false // Existing percentage/custom colgroups retain native sizing.
    }
  })
  const sized = columns.some((col) => col.minWidth !== undefined) && measurable
  let maximum: number | undefined
  // On a wide scoreboard the name should grow, but not at the expense of the
  // problem matrix. Once a track hits its ceiling, share its surplus between
  // the remaining tracks. Breakpoints depend only on schema, never row data.
  const bands = [{ reserved: fixed, weight: flexible }]
  if (sized && flexCount > 0) {
    const caps = columns.flatMap((col, i) => {
      if (widths[i] || col.maxWidth == null) return []
      const min = col.minWidth ?? DEFAULT_FLEX_MIN
      return [{ min, max: Math.max(min, col.maxWidth) }]
    }).sort((a, b) => a.max / a.min - b.max / b.min)
    let reserved = fixed
    let weight = flexible
    caps.forEach((cap, i) => {
      reserved += cap.max
      weight -= cap.min
      const next = caps[i + 1]
      // All problem tracks have the same ratio: just one breakpoint, even on a 100-problem board.
      if (weight > 0 && (!next || cap.max * next.min !== next.max * cap.min)) {
        bands.push({ reserved, weight })
      }
    })
    if (!weight) maximum = reserved
  }
  // A three-problem practice board need not stretch three scores across a 2K display.
  const minimum = Math.max(maximum == null ? DEFAULT_TABLE_MIN : 0, fixed + flexible)
  return {
    maxWidth: maximum == null ? undefined : maximum + 'px',
    selectWidth: SELECT_WIDTH + 'px',
    minWidth: minWidth ?? (measurable ? minimum : DEFAULT_TABLE_MIN) + 'px',
    widths: widths.map((width, i) => {
      if (width || !sized || flexCount < 2) return width
      // Percent/px sums on <col> are ignored by fixed-table layout. Resolve
      // against the table wrapper's inline size instead, including in dialogs.
      const col = columns[i]!
      const floor = col.minWidth ?? DEFAULT_FLEX_MIN
      const terms = bands.map(({ reserved, weight }) => `calc((100cqi - ${reserved}px) * ${floor / weight})`)
      const allocated = terms.length === 1 ? terms[0]! : `max(${terms.join(', ')})`
      return col.maxWidth == null ? allocated : `min(${Math.max(floor, col.maxWidth)}px, ${allocated})`
    }),
  }
}
