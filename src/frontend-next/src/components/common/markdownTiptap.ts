import { InputRule, Node, type Editor } from '@tiptap/core'
import { Plugin, TextSelection } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'
import type { Node as ProseMirrorNode } from '@tiptap/pm/model'
import { highlightCode } from '@/components/ui/code-block/highlighter'
import StarterKit from '@tiptap/starter-kit'
import CodeBlock from '@tiptap/extension-code-block'
import Image from '@tiptap/extension-image'
import Link from '@tiptap/extension-link'
import Placeholder from '@tiptap/extension-placeholder'
import Table from '@tiptap/extension-table'
import TableRow from '@tiptap/extension-table-row'
import TableCell from '@tiptap/extension-table-cell'
import TableHeader from '@tiptap/extension-table-header'
import { Markdown, type MarkdownStorage, type MarkdownNodeSpec } from 'tiptap-markdown'
import MarkdownIt from 'markdown-it'
import katexPlugin from '@vscode/markdown-it-katex'
import katex from 'katex'
import { renderMarkdown, renderStatementMarkdown } from '@/utils/markdown'

const rawHtmlParser = new MarkdownIt({ html: true })
const mathParserReady = new WeakSet<object>()

// Documents containing raw HTML are always editable as source, never silently
// normalized by ProseMirror's schema. The existing sanitized preview still works.
export function hasRawMarkdownHtml(source: string): boolean {
  const env: Parameters<typeof rawHtmlParser.parse>[1] = {}
  const tokens = rawHtmlParser.parse(source, env)
  // Reference definitions (including unused ones) belong to source mode.
  return Boolean(env.references && Object.keys(env.references).length) || tokens.some((token) =>
    token.type === 'html_block' || token.children?.some((child) => child.type === 'html_inline'),
  )
}

export function editorMarkdown(editor: Editor): string {
  return (editor.storage.markdown as MarkdownStorage).getMarkdown()
}

export function canRoundTripMarkdown(source: string, converted: string, enableHtml: boolean): boolean {
  if (hasRawMarkdownHtml(source)) return false
  const render = enableHtml ? renderStatementMarkdown : renderMarkdown
  const normalize = (html: string) => {
    const template = document.createElement('template')
    template.innerHTML = html
    // The formula's own delimiter line is not part of its visible content.
    for (const annotation of template.content.querySelectorAll('annotation[encoding="application/x-tex"]')) {
      annotation.textContent = annotation.textContent?.replace(/^[ \t\r\n]+|[ \t\r\n]+$/g, '') ?? ''
    }
    return template.innerHTML
  }
  return normalize(render(source)) === normalize(render(converted))
}

function mathExtension(display: boolean) {
  const name = display ? 'blockMath' : 'inlineMath'
  const tag = display ? 'div' : 'span'
  return Node.create({
    name,
    group: display ? 'block' : 'inline',
    inline: !display,
    atom: true,
    selectable: true,
    addAttributes() {
      return { latex: { default: '', parseHTML: (element: HTMLElement) => element.getAttribute('data-latex') ?? '' } }
    },
    parseHTML() { return [{ tag: tag + '[data-editor-math="' + name + '"]' }] },
    renderHTML({ node }) { return [tag, { 'data-editor-math': name, 'data-latex': node.attrs.latex }] },
    addInputRules() {
      return [new InputRule({
        find: display ? /^\$\$([^$\n]+)\$\$$/ : /(?:^|(?<=[^$\\]))\$([^$\n]+)\$$/,
        handler: ({ state, range, match }) => {
          const node = this.type.create({ latex: match[1] })
          const tr = state.tr
          if (!display) {
            tr.replaceWith(range.from, range.to, node)
            tr.setSelection(TextSelection.near(tr.doc.resolve(range.from + node.nodeSize), 1))
          } else {
            const start = state.doc.resolve(range.from)
            if (start.depth !== 1 || start.parent.type.name !== 'paragraph' ||
                start.parentOffset !== 0 || range.to !== start.end()) return null
            const from = start.before()
            tr.replaceWith(from, start.after(), [node, state.schema.nodes.paragraph!.create()])
            tr.setSelection(TextSelection.create(tr.doc, from + node.nodeSize + 1))
          }
          tr.scrollIntoView()
        },
      })]
    },
    addStorage() {
      const spec: MarkdownNodeSpec = {
        serialize(state, node) {
          state.write(display ? '$$\n' + node.attrs.latex.replace(/\n$/, '') + '\n$$' : '$' + node.attrs.latex + '$')
          if (display) state.closeBlock(node)
        },
        parse: {
          setup(md) {
            if (display || mathParserReady.has(md)) return
            mathParserReady.add(md)
            // The same dollar-delimiter parser used by the platform renderer.
            md.use(katexPlugin)
            const escape = (text: string) => md.utils.escapeHtml(text)
            const inline = (tokens: Array<{ content: string }>, i: number) =>
              '<span data-editor-math="inlineMath" data-latex="' + escape(tokens[i]!.content) + '"></span>'
            const block = (tokens: Array<{ content: string }>, i: number) =>
              '<div data-editor-math="blockMath" data-latex="' + escape(tokens[i]!.content) + '"></div>'
            md.renderer.rules.math_inline = inline
            md.renderer.rules.math_block = block
            md.renderer.rules.math_inline_block = block
            md.renderer.rules.math_inline_bare_block = block
          },
        },
      }
      return { markdown: spec }
    },
    addNodeView() {
      return ({ editor, node, getPos }) => {
        let current = node
        const dom = document.createElement(tag)
        dom.className = display ? 'tiptap-math tiptap-math-block' : 'tiptap-math tiptap-math-inline'
        dom.contentEditable = 'false'
        dom.tabIndex = 0
        dom.dataset.editorMath = name
        let input: HTMLInputElement | HTMLTextAreaElement | undefined
        const render = () => {
          dom.replaceChildren()
          dom.setAttribute('aria-label', current.attrs.latex)
          katex.render(current.attrs.latex, dom, { displayMode: display, trust: false, throwOnError: false })
        }
        const finish = (save: boolean) => {
          if (!input) return
          const value = input.value
          input = undefined
          const pos = getPos()
          if (save && !editor.isDestroyed && typeof pos === 'number' && value !== current.attrs.latex &&
              editor.state.doc.nodeAt(pos)?.type === current.type) {
            editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...current.attrs, latex: value }))
          }
          render()
        }
        const edit = (event: Event) => {
          if (!editor.isEditable || input) return
          event.preventDefault()
          event.stopPropagation()
          input = document.createElement(display ? 'textarea' : 'input')
          input.value = current.attrs.latex
          input.setAttribute('aria-label', 'LaTeX')
          input.className = 'tiptap-math-input'
          input.addEventListener('blur', () => finish(true), { once: true })
          input.addEventListener('keydown', (event) => {
            const e = event as KeyboardEvent
            if (e.key === 'Escape' || (e.key === 'Enter' && (!display || e.ctrlKey || e.metaKey))) {
              e.preventDefault()
              e.stopPropagation()
              finish(e.key !== 'Escape')
              editor.view.focus()
            }
          })
          dom.replaceChildren(input)
          input.focus()
          input.select()
        }
        dom.addEventListener('click', edit)
        dom.addEventListener('keydown', (event) => { if (!input && (event as KeyboardEvent).key === 'Enter') edit(event) })
        render()
        return {
          dom,
          stopEvent: (event) => !!input && input.contains(event.target as globalThis.Node),
          ignoreMutation: () => true,
          update(updated) {
            if (updated.type !== current.type) return false
            current = updated
            if (!input) render()
            return true
          },
        }
      }
    },
  })
}

function codeDecorations(doc: ProseMirrorNode): DecorationSet {
  const decorations: Decoration[] = []
  doc.descendants((node, pos) => {
    if (node.type.name !== 'codeBlock' || !node.attrs.language || node.textContent.length > 20000) return
    const lines = highlightCode(node.textContent, node.attrs.language)
    if (!lines) return
    let offset = pos + 1
    for (const line of lines) {
      for (const token of line) {
        if (token.className && token.content.length) {
          decorations.push(Decoration.inline(offset, offset + token.content.length, { class: token.className }))
        }
        offset += token.content.length
      }
      offset++
    }
  })
  return DecorationSet.create(doc, decorations)
}

const SafeCodeBlock = CodeBlock.extend({
  addProseMirrorPlugins() {
    return [
      ...(this.parent?.() ?? []),
      new Plugin<DecorationSet>({
        state: {
          init: (_, state) => codeDecorations(state.doc),
          apply: (tr, value) => tr.docChanged ? codeDecorations(tr.doc) : value,
        },
        props: { decorations(state) { return this.getState(state) } },
      }),
    ]
  },
  addStorage() {
    const spec: MarkdownNodeSpec = {
      serialize(state, node) {
        const longest = Math.max(2, ...(node.textContent.match(/`+/g) ?? []).map((run) => run.length))
        const fence = '`'.repeat(longest + 1)
        state.write(fence + (node.attrs.language || '') + '\n')
        state.text(node.textContent, false)
        state.ensureNewLine()
        state.write(fence)
        state.closeBlock(node)
      },
    }
    return { markdown: spec }
  },
})

export function markdownTiptapExtensions(placeholder: () => string) {
  return [
    StarterKit.configure({ gapcursor: false, codeBlock: false }),
    SafeCodeBlock,
    Link.configure({ openOnClick: false, autolink: true }),
    Image.configure({ inline: true, allowBase64: false }),
    Table.configure({ resizable: false }),
    TableRow, TableCell, TableHeader,
    mathExtension(false), mathExtension(true),
    Placeholder.configure({ placeholder }),
    Markdown.configure({ html: false, breaks: false, transformPastedText: true, transformCopiedText: true }),
  ]
}

export function indentTiptapParagraphs(editor: Editor): boolean {
  const { state } = editor
  const { from, to, empty } = state.selection
  const edits: Array<{ from: number; to: number }> = []
  state.doc.forEach((node, offset) => {
    if (node.type.name !== 'paragraph') return
    const start = offset + 1, end = offset + node.nodeSize - 1
    if (empty ? from < start || from > end : from > end || to <= start) return
    const prefix = /^[ \u3000]*/.exec(node.firstChild?.isText ? node.firstChild.text ?? '' : '')![0]
    if ((prefix.match(/\u3000/g)?.length ?? 0) >= 2) return
    edits.push({ from: start, to: start + prefix.length })
  })
  if (!edits.length) return false
  const tr = state.tr
  for (const edit of edits.reverse()) tr.insertText('\u3000\u3000', edit.from, edit.to)
  tr.setSelection(TextSelection.create(tr.doc, tr.mapping.map(state.selection.anchor, 1), tr.mapping.map(state.selection.head, 1)))
  editor.view.dispatch(tr.scrollIntoView())
  editor.view.focus()
  return true
}
