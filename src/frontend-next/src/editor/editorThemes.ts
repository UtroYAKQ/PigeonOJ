import type { Extension } from '@codemirror/state'
import { duotoneDark, duotoneLight } from '@uiw/codemirror-theme-duotone'
import { githubDark, githubLight } from '@uiw/codemirror-theme-github'
import { materialDark, materialLight } from '@uiw/codemirror-theme-material'
import { vscodeDark, vscodeLight } from '@uiw/codemirror-theme-vscode'
import { xcodeDark, xcodeLight } from '@uiw/codemirror-theme-xcode'

import type { EditorThemeValue } from './editorThemeOptions'

export interface EditorThemeExtensions {
  light: Extension
  dark: Extension
}

export const EDITOR_THEME_EXTENSIONS: Record<
  Exclude<EditorThemeValue, 'default'>,
  EditorThemeExtensions
> = {
  github: { light: githubLight, dark: githubDark },
  vscode: { light: vscodeLight, dark: vscodeDark },
  material: { light: materialLight, dark: materialDark },
  xcode: { light: xcodeLight, dark: xcodeDark },
  duotone: { light: duotoneLight, dark: duotoneDark },
}

export function editorThemeExtension(value: EditorThemeValue, dark: boolean): Extension {
  if (value === 'default') return []
  const extensions = EDITOR_THEME_EXTENSIONS[value]
  return dark ? extensions.dark : extensions.light
}