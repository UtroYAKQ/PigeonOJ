import { ref } from 'vue'

import type { EditorPreferences } from '@/editor/editorPreferences'
import { isEditorThemeValue, type EditorThemeValue } from '@/editor/editorThemeOptions'

const STORAGE_KEY = 'pigeonoj.editor-theme'

function readStoredTheme(): EditorThemeValue {
  try {
    const value = localStorage.getItem(STORAGE_KEY)
    return isEditorThemeValue(value) ? value : 'default'
  } catch {
    return 'default'
  }
}

export const editorTheme = ref<EditorThemeValue>(readStoredTheme())
export const editorPreview = ref<EditorPreferences | null>(null)

export function useEditorPreferences(): {
  editorTheme: typeof editorTheme
  editorPreview: typeof editorPreview
} {
  return { editorTheme, editorPreview }
}

export function setEditorTheme(value: string): void {
  if (!isEditorThemeValue(value)) return
  editorTheme.value = value
  try {
    localStorage.setItem(STORAGE_KEY, value)
  } catch {
    /* ignore quota / privacy mode */
  }
}

export function setEditorPreview(preferences: EditorPreferences): void {
  editorPreview.value = preferences
}

export function clearEditorPreview(): void {
  editorPreview.value = null
}