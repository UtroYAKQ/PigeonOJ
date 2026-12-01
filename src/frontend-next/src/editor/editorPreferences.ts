import type { EditorThemeValue } from './editorThemeOptions'

export interface EditorPreferences {
  theme: EditorThemeValue
  fontFamily: string
  fontSize: number
}

export const DEFAULT_EDITOR_FONT_FAMILY = 'jetbrains-mono'
export const DEFAULT_EDITOR_FONT_SIZE = 14
export const EDITOR_FONT_SIZE_MIN = 11
export const EDITOR_FONT_SIZE_MAX = 24

export function clampEditorFontSize(value: number): number {
  return Math.min(EDITOR_FONT_SIZE_MAX, Math.max(EDITOR_FONT_SIZE_MIN, value))
}