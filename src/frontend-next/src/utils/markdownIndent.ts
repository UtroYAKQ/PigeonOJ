import { markdownParagraphLines } from './markdown'

const INDENT = '\u3000\u3000'

interface IndentEdit {
  from: number
  to: number
  replacement: string
  selectionStart: number
  selectionEnd: number
}

/** Indent only top-level Markdown paragraphs; never rewrite lists, code, or quotes. */
export function firstLineIndent(source: string, start: number, end: number): IndentEdit | null {
  const lineStarts = [0]
  for (const match of source.matchAll(/\r\n|\n|\r/g)) {
    lineStarts.push(match.index! + match[0].length)
  }
  const edits: Array<{ from: number; to: number }> = []
  const paragraphs = markdownParagraphLines(source)
  // An empty new paragraph has no parser token yet. Probe it as ordinary text
  // before inserting spaces, so an empty line in an unfinished fence/list
  // can never be mistaken for a paragraph.
  const lastStart = lineStarts.at(-1)!
  if (start === end && start >= lastStart && /^ {0,3}$/.test(source.slice(lastStart))) {
    const probe = markdownParagraphLines(source + 'text')
    if (probe.some(([line]) => line === lineStarts.length - 1)) {
      paragraphs.push([lineStarts.length - 1, lineStarts.length])
    }
  }
  for (const [first, after] of paragraphs) {
    const from = lineStarts[first]!
    const limit = lineStarts[after] ?? source.length
    const touched = start === end
      ? start >= from && (start < limit || (after >= lineStarts.length && start === limit))
      : from < end && limit > start
    if (!touched) continue
    const prefix = /^[ \u3000]*/.exec(source.slice(from))![0]
    // Existing indentation is not accumulated when the button is pressed twice.
    if (prefix.split('\u3000').length > 2) continue
    edits.push({ from, to: from + prefix.length })
  }
  if (!edits.length) return null

  function mapPosition(pos: number): number {
    let shift = 0
    for (const edit of edits) {
      if (pos < edit.from) break
      if (pos <= edit.to) return edit.from + shift + INDENT.length
      shift += INDENT.length - (edit.to - edit.from)
    }
    return pos + shift
  }

  const from = edits[0]!.from
  const to = edits.at(-1)!.to
  let replacement = source.slice(from, to)
  for (const edit of [...edits].reverse()) {
    replacement = replacement.slice(0, edit.from - from) + INDENT + replacement.slice(edit.to - from)
  }
  return { from, to, replacement, selectionStart: mapPosition(start), selectionEnd: mapPosition(end) }
}
