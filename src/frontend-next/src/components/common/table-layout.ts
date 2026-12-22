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
  const minimum = Math.max(DEFAULT_TABLE_MIN, fixed + flexible)
  return {
    selectWidth: SELECT_WIDTH + 'px',
    minWidth: minWidth ?? (measurable ? minimum : DEFAULT_TABLE_MIN) + 'px',
    widths: widths.map((width, i) => {
      if (width || !sized || flexCount < 2) return width
      // Percent/px sums on <col> are ignored by fixed-table layout. Resolve
      // against the table wrapper's inline size instead, including in dialogs.
      const share = (columns[i]!.minWidth ?? DEFAULT_FLEX_MIN) / flexible
      return `calc((100cqi - ${fixed}px) * ${share})`
    }),
  }
}
