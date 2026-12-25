import { describe, expect, it } from 'vitest'

import { createFoldMarker } from './foldMarker'

describe('fold gutter marker', () => {
  it.each([
    [true, 'Fold line', 'M3.5 5.75 8 10.25 12.5 5.75'],
    [false, 'Unfold line', 'M5.75 3.5 10.25 8 5.75 12.5'],
  ])('renders a centered vector marker for open=%s without changing the gutter action', (open, label, geometry) => {
    const marker = createFoldMarker(open)
    const icon = marker.querySelector('svg')!
    expect(marker.className).toBe('cm-foldMarker')
    expect(marker.dataset.foldOpen).toBe(String(open))
    expect(marker.hasAttribute('title')).toBe(false)
    expect(marker.getAttribute('aria-label')).toBe(label)
    expect(marker.getAttribute('role')).toBe('img')
    expect(marker.hasAttribute('tabindex')).toBe(false)
    expect(marker.textContent).toBe('')
    expect(icon.namespaceURI).toBe('http://www.w3.org/2000/svg')
    expect(icon.getAttribute('viewBox')).toBe('0 0 16 16')
    expect(icon.getAttribute('stroke')).toBe('currentColor')
    expect(icon.getAttribute('aria-hidden')).toBe('true')
    expect(icon.getAttribute('focusable')).toBe('false')
    expect(icon.querySelector('path')?.getAttribute('d')).toBe(geometry)
  })
})
