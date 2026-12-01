/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
declare module 'markdown-it-highlightjs/core' {
  import type MarkdownIt from 'markdown-it'

  const plugin: (md: MarkdownIt, opts?: Record<string, unknown>) => void
  export default plugin
}
declare module '@uiw/codemirror-theme-github' {
  import type { Extension } from '@codemirror/state'

  export const githubLight: Extension
  export const githubDark: Extension
}

declare module '@uiw/codemirror-theme-duotone' {
  import type { Extension } from '@codemirror/state'

  export const duotoneLight: Extension
  export const duotoneDark: Extension
}

declare module '@uiw/codemirror-theme-vscode' {
  import type { Extension } from '@codemirror/state'

  export const vscodeLight: Extension
  export const vscodeDark: Extension
}

declare module '@uiw/codemirror-theme-material' {
  import type { Extension } from '@codemirror/state'

  export const materialLight: Extension
  export const materialDark: Extension
}

declare module '@uiw/codemirror-theme-xcode' {
  import type { Extension } from '@codemirror/state'

  export const xcodeLight: Extension
  export const xcodeDark: Extension
}
