import { describe, expect, it } from 'vitest'
import { firstLineIndent } from './markdownIndent'
import { renderMarkdown } from './markdown'

const indent = '\u3000\u3000'
function apply(source: string, start: number, end = start) {
  const edit = firstLineIndent(source, start, end)
  return edit ? source.slice(0, edit.from) + edit.replacement + source.slice(edit.to) : source
}

describe('firstLineIndent', () => {
  it('indents the current paragraph start and restores caret even on a continuation line', () => {
    const source = 'one\ncontinued\n\nother'
    const caret = 'one\ncont'.length
    const edit = firstLineIndent(source, caret, caret)!
    expect(apply(source, caret)).toBe(indent + source)
    expect(edit.selectionStart).toBe(caret + indent.length)
    expect(edit.selectionEnd).toBe(edit.selectionStart)
  })

  it('normalizes a partial indentation and does not stack on repeated presses', () => {
    const source = '  \u3000first'
    const edited = apply(source, source.length)
    expect(edited).toBe(indent + 'first')
    expect(firstLineIndent(edited, edited.length, edited.length)).toBeNull()
    expect(apply(indent + '\u3000first', 6)).toBe(indent + '\u3000first')
  })

  it('keeps actual text selected, and indents only selected paragraphs', () => {
    const source = 'A\n\n# heading\n\nB\n\nC'
    const end = source.indexOf('B') + 1
    const edit = firstLineIndent(source, 0, end)!
    const result = apply(source, 0, end)
    expect(result).toBe(indent + 'A\n\n# heading\n\n' + indent + 'B\n\nC')
    expect(edit.selectionStart).toBe(2)
    expect(result.slice(edit.selectionStart, edit.selectionEnd)).toBe('A\n\n# heading\n\n' + indent + 'B')
  })

  it.each([
    '# heading',
    'heading\n=====',
    '~~~cpp\ncode\n~~~',
    '```cpp\ncode\n```',
    '    indented code',
    '\tindented code',
    '> quote\nlazy quote',
    '- list\n\n  continuation',
    '1. list\n   continuation',
    '| A | B |\n|---|---|\n| 1 | 2 |',
    '<div>\nhtml\n</div>',
    '[ref]: /path',
    '$$\nx^2\n$$',
    '---',
  ])('leaves nonparagraph structure unchanged: %s', (source) => {
    expect(apply(source, 0, source.length)).toBe(source)
    const caret = source.indexOf('\n') + 1
    expect(apply(source, caret)).toBe(source)
  })

  it('can indent an empty new paragraph but not a blank separator or open fence', () => {
    expect(apply('', 0)).toBe(indent)
    expect(apply('previous\n\n', 10)).toBe('previous\n\n' + indent)
    expect(apply('A\n\nB', 2)).toBe('A\n\nB')
    const open = '```cpp\ncode\n\n'
    expect(apply(open, open.length)).toBe(open)
  })

  it('renders full-width paragraph indentation without altering code block semantics', () => {
    const source = 'Paragraph\n\n    code\n\n```cpp\nint x = 1;\n```'
    const result = apply(source, 2)
    const node = document.createElement('div')
    node.innerHTML = renderMarkdown(result)
    expect(node.querySelector('p')?.textContent).toBe(indent + 'Paragraph')
    expect(node.querySelectorAll('pre')).toHaveLength(2)
    expect(node.querySelectorAll('pre')[0]?.textContent).toContain('code')
    expect(node.querySelectorAll('pre')[1]?.textContent).toContain('int x = 1;')
  })
})
