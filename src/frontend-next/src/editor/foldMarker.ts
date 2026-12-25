const SVG_NS = 'http://www.w3.org/2000/svg'

/** Keep the gutter's fold action while avoiding font-dependent Unicode glyph alignment. */
export function createFoldMarker(open: boolean): HTMLElement {
  const marker = document.createElement('span')
  const label = open ? 'Fold line' : 'Unfold line'
  marker.className = 'cm-foldMarker'
  marker.dataset.foldOpen = String(open)
  marker.setAttribute('role', 'img')
  marker.setAttribute('aria-label', label)

  const icon = document.createElementNS(SVG_NS, 'svg')
  icon.setAttribute('viewBox', '0 0 16 16')
  icon.setAttribute('fill', 'none')
  icon.setAttribute('stroke', 'currentColor')
  icon.setAttribute('stroke-width', '1.5')
  icon.setAttribute('stroke-linecap', 'round')
  icon.setAttribute('stroke-linejoin', 'round')
  icon.setAttribute('aria-hidden', 'true')
  icon.setAttribute('focusable', 'false')

  const path = document.createElementNS(SVG_NS, 'path')
  path.setAttribute('d', open ? 'M3.5 5.75 8 10.25 12.5 5.75' : 'M5.75 3.5 10.25 8 5.75 12.5')
  icon.append(path)
  marker.append(icon)
  return marker
}
