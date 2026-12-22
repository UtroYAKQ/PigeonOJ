import type { VNode } from 'vue'

export interface AppTableColumn<T = any> {
  key: string
  title?: string
  headerHint?: string
  /** Fixed column width. Omit for a flexible text column. */
  width?: string
  /** Flexible column's readable width (including padding), also its share of spare space. */
  minWidth?: number
  /** Optional ceiling for a flexible column; uncapped columns absorb spare space. */
  maxWidth?: number
  align?: 'left' | 'center' | 'right'
  headerClass?: string
  cellClass?: string
  cell?: (row: T, index: number) => VNode | string | number | null
}
