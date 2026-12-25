// CodeMirror 6 主题：只保留结构（行高/间距/浮层），颜色统一走 main.css 的 --code-* 变量，
// 明暗由 html.dark 切换变量，无需维护两套色板。
import type { Extension } from '@codemirror/state'
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language'
import { EditorView } from '@codemirror/view'
import { tags as t } from '@lezer/highlight'

const pigeonHighlight = HighlightStyle.define([
  { tag: t.comment, color: 'var(--code-comment)', fontStyle: 'italic' },
  { tag: t.string, color: 'var(--code-string)' },
  { tag: t.special(t.string), color: 'var(--code-escape)' },
  { tag: [t.number, t.bool, t.null, t.atom], color: 'var(--code-number)' },
  { tag: [t.keyword, t.controlKeyword, t.moduleKeyword, t.operatorKeyword], color: 'var(--code-keyword)' },
  { tag: [t.typeName, t.className, t.namespace, t.typeOperator], color: 'var(--code-type)' },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: 'var(--code-function)' },
  { tag: [t.meta, t.processingInstruction, t.macroName], color: 'var(--code-meta)' },
  { tag: [t.variableName, t.propertyName], color: 'var(--code-fg)' },
])

const themeRules: Record<string, Record<string, string>> = {
  '&': { color: 'var(--code-fg)', backgroundColor: 'var(--code-bg)', height: '100%' },
  '.cm-scroller': {
    fontFamily: 'var(--cm-font-family, ui-monospace, SFMono-Regular, Menlo, Consolas, monospace)',
    fontSize: 'var(--cm-font-size, 14px)',
    lineHeight: '1.4',
    scrollbarWidth: 'thin',
    scrollbarColor: 'var(--code-scrollbar-thumb) transparent',
  },
  // 滚动条：细、圆角、半透明 thumb，hover 加深（VS Code / CM 社区常见做法）
  '.cm-scroller::-webkit-scrollbar': { width: '10px', height: '10px' },
  '.cm-scroller::-webkit-scrollbar-track': { background: 'transparent' },
  '.cm-scroller::-webkit-scrollbar-thumb': {
    backgroundColor: 'var(--code-scrollbar-thumb)',
    borderRadius: '9999px',
    border: '2px solid transparent',
    backgroundClip: 'content-box',
  },
  '.cm-scroller::-webkit-scrollbar-thumb:hover': {
    backgroundColor: 'var(--code-scrollbar-thumb-hover)',
  },
  '.cm-scroller::-webkit-scrollbar-corner': { background: 'transparent' },
  '.cm-content': { padding: '0 0 10px', caretColor: 'var(--code-cursor)' },
  '.cm-line': { padding: '0 2px 0 0' },
  '.cm-gutters': { backgroundColor: 'var(--code-bg)', border: 'none', color: 'var(--code-gutter-fg)' },
  '.cm-lineNumbers .cm-gutterElement': { padding: '0 6px 0 10px', minWidth: '30px' },
  '.cm-activeLineGutter': { backgroundColor: 'transparent', color: 'var(--code-gutter-active-fg)' },
  '.cm-activeLine': { backgroundColor: 'var(--code-active-line)' },
  '.cm-cursor, .cm-dropCursor': {
    borderLeftColor: 'var(--code-cursor)',
    borderLeftWidth: '2px',
    marginLeft: '0',
  },
  '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground, .cm-content ::selection': {
    backgroundColor: 'var(--code-selection) !important',
  },
  '.cm-selectionMatch': { backgroundColor: 'var(--code-selection-match)' },
  '.cm-tooltip': {
    border: '1px solid var(--code-tooltip-border)',
    borderRadius: 'var(--radius-lg)',
    backgroundColor: 'var(--code-tooltip-bg)',
    color: 'var(--code-tooltip-fg)',
    boxShadow: 'var(--code-shadow)',
    overflow: 'hidden',
  },
  '.cm-tooltip-autocomplete > ul': { fontFamily: 'inherit', maxHeight: '260px' },
  '.cm-tooltip-autocomplete > ul > li': { padding: '2px 8px' },
  '.cm-tooltip-autocomplete > ul > li[aria-selected]': {
    backgroundColor: 'var(--code-selected-bg)',
    color: 'var(--code-tooltip-fg)',
  },
  '.cm-completionIcon': { marginRight: '6px' },
  '.cm-completionDetail': { fontSize: '12px', color: 'var(--code-detail-fg)' },
  '.cm-completionMatchedText': {
    fontWeight: '600',
    textDecoration: 'none',
    color: 'var(--code-highlight-fg)',
  },
  '.cm-panels': {
    fontFamily: 'inherit',
    borderTop: '1px solid var(--code-panel-border)',
    backgroundColor: 'var(--code-panel-bg)',
    color: 'var(--code-fg)',
  },
  '.cm-searchMatch': { borderRadius: '2px', backgroundColor: 'var(--code-selection-match)' },
}

const lightTheme = EditorView.theme(themeRules, { dark: false })
const darkTheme = EditorView.theme(themeRules, { dark: true })

/** 自适应高度：容器随内容撑开，去掉内部滚动条 */
export const autoHeightTheme = EditorView.theme({
  '&': { height: 'auto' },
  '.cm-scroller': { overflow: 'visible' },
})

/** 与配色无关的布局规则：默认主题和第三方主题共用，切换时只换颜色 */
export const editorBaseTheme = EditorView.theme({
  '&': { height: '100%' },
  '&.cm-editor .cm-scroller': {
    fontFamily: 'var(--cm-font-family, ui-monospace, SFMono-Regular, Menlo, Consolas, monospace)',
    fontSize: 'var(--cm-font-size, 14px)',
    lineHeight: '1.4',
    fontVariantLigatures: 'var(--cm-ligatures, normal)',
    scrollbarWidth: 'thin',
  },
  '.cm-content': { padding: '0 0 10px' },
  '.cm-line': { padding: '0 2px 0 0' },
  '.cm-gutters': { border: 'none' },
  '.cm-lineNumbers .cm-gutterElement': { padding: '0 6px 0 10px', minWidth: '30px' },
  // A wrapped logical line may be taller than one row. Center the icon inside
  // only its first visual line, rather than the entire gutter element.
  '.cm-foldGutter .cm-foldMarker': {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    width: '0.85em',
    height: '1.4em',
    padding: '0',
  },
  // Follow desktop editor conventions without moving the gutter or hiding
  // controls on touch devices. Collapsed ranges must remain discoverable.
  '@media (hover: hover) and (pointer: fine)': {
    '.cm-gutters:not(:hover) .cm-foldMarker[data-fold-open="true"]': { opacity: '0' },
  },
  '.cm-foldMarker svg': {
    display: 'block',
    width: '0.85em',
    height: '0.85em',
    flexShrink: '0',
  },
  '.cm-cursor, .cm-dropCursor': {
    borderLeftWidth: '2px',
    marginLeft: '0',
  },
  '.cm-tooltip-autocomplete > ul': { fontFamily: 'inherit', maxHeight: '260px' },
  '.cm-tooltip-autocomplete > ul > li': { padding: '2px 8px' },
  '.cm-completionIcon': { marginRight: '6px' },
  '.cm-completionDetail': { fontSize: '12px' },
  '.cm-panels': { fontFamily: 'inherit' },
})

export function themeExtension(dark: boolean): Extension {
  return [dark ? darkTheme : lightTheme, editorBaseTheme, syntaxHighlighting(pigeonHighlight)]
}