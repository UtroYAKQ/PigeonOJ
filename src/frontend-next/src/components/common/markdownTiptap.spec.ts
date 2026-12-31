import { Editor } from '@tiptap/vue-3'
import { describe, expect, it } from 'vitest'
import { markdownTiptapExtensions, editorMarkdown, canRoundTripMarkdown, indentTiptapParagraphs, hasRawMarkdownHtml } from './markdownTiptap'

describe('markdown Tiptap', () => {
  it.each([
    '# 标题\n\n公式 $x^2$。\n\n```cpp\nint x = 1;\n```',
    '数学 $x$\n\n$$\nx^2 + y^2\n$$',
    '$$x^2$$',
    '正文\n\n| A | B |\n| --- | --- |\n| 1 | 2 |',
    '**加粗** [链接](https://example.com) ![图片](/api/v1/files/example.png)',
    '　　首行缩进',
    '普通正文',
  ])('round-trips %s', (source) => {
    const editor = new Editor({ content: '', extensions: markdownTiptapExtensions(() => '') })
    try {
      editor.commands.setContent(source, false, { preserveWhitespace: true })
      const converted = editorMarkdown(editor)
      expect(canRoundTripMarkdown(source, converted, false)).toBe(true)
    } finally { editor.destroy() }
  })
  it('indents an empty paragraph with full-width spaces and does not stack', () => {
    const editor = new Editor({ content: '', extensions: markdownTiptapExtensions(() => '') })
    try {
      expect(indentTiptapParagraphs(editor)).toBe(true)
      expect(editorMarkdown(editor)).toBe('\u3000\u3000')
      expect(editor.state.selection.from).toBe(3)
      expect(indentTiptapParagraphs(editor)).toBe(false)
      editor.commands.insertContent('正文')
      expect(editorMarkdown(editor)).toBe('\u3000\u3000正文')
    } finally { editor.destroy() }
  })
})

it.each([['$a^2$', 'inlineMath'], ['$$x^3$$', 'blockMath']])(
  'converts typed formulas without preserving duplicate delimiters (%s)', (source, type) => {
    const editor = new Editor({ content: '', extensions: markdownTiptapExtensions(() => '') })
    try {
      for (const char of source) {
        const { from, to } = editor.view.state.selection
        const handled = editor.view.someProp('handleTextInput', (fn) =>
          fn(editor.view, from, to, char, () => editor.view.state.tr.insertText(char, from, to)),
        )
        if (!handled) editor.view.dispatch(editor.view.state.tr.insertText(char, from, to))
      }
      const nodes: string[] = []
      editor.state.doc.descendants((node) => { nodes.push(node.type.name) })
      expect(nodes).toContain(type)
      const converted = editorMarkdown(editor)
      expect(canRoundTripMarkdown(source, converted, false)).toBe(true)
      if (type === 'inlineMath') expect(converted).toBe(source)
    } finally { editor.destroy() }
  },
)

it('keeps raw HTML and reference definitions out of schema conversion but not escaped/code content', () => {
  expect(hasRawMarkdownHtml('<div style="display:none">text</div>')).toBe(true)
  expect(hasRawMarkdownHtml('[unused]: https://example.com')).toBe(true)
  expect(hasRawMarkdownHtml('`<div>`')).toBe(false)
  expect(hasRawMarkdownHtml('```html\n<div>code</div>\n```')).toBe(false)
})

it('stores only the uploaded URL and preserves fences containing literal backticks', () => {
  const editor = new Editor({ content: '', extensions: markdownTiptapExtensions(() => '') })
  try {
    editor.commands.setImage({ src: '/api/v1/files/fixture.png', alt: '图' })
    expect(editorMarkdown(editor)).toBe('![图](/api/v1/files/fixture.png)')
    const source = '````cpp\n// ```\nint x;\n````'
    editor.commands.setContent(source, false, { preserveWhitespace: true })
    expect(editorMarkdown(editor)).toBe(source)
  } finally { editor.destroy() }
})
