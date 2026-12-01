export const EDITOR_THEME_OPTIONS = [
  { value: 'default', label: '' },
  { value: 'github', label: 'GitHub' },
  { value: 'vscode', label: 'VS Code' },
  { value: 'material', label: 'Material' },
  { value: 'xcode', label: 'Xcode' },
  { value: 'duotone', label: 'Duotone' },
] as const

export type EditorThemeValue = (typeof EDITOR_THEME_OPTIONS)[number]['value']
export type EditorThemeOption = (typeof EDITOR_THEME_OPTIONS)[number]

export function isEditorThemeValue(value: unknown): value is EditorThemeValue {
  return (
    typeof value === 'string' && EDITOR_THEME_OPTIONS.some((option) => option.value === value)
  )
}