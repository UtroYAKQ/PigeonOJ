import { beforeEach, describe, expect, it } from 'vitest'

import {
  clearEditorPreview,
  editorPreview,
  editorTheme,
  setEditorPreview,
  setEditorTheme,
} from './useEditorPreferences'

describe('useEditorPreferences', () => {
  beforeEach(() => {
    window.localStorage.clear()
    setEditorTheme('default')
    clearEditorPreview()
  })

  it('默认主题为 default', () => {
    expect(editorTheme.value).toBe('default')
  })

  it('设置合法主题会持久化到 localStorage', () => {
    setEditorTheme('material')

    expect(editorTheme.value).toBe('material')
    expect(window.localStorage.getItem('pigeonoj.editor-theme')).toBe('material')
  })

  it('忽略非法主题值', () => {
    setEditorTheme('not-a-theme')

    expect(editorTheme.value).toBe('default')
  })

  it('预览态只影响显示，可设置与清除', () => {
    setEditorPreview({ theme: 'xcode', fontFamily: 'fira-code', fontSize: 18 })

    expect(editorPreview.value).toEqual({
      theme: 'xcode',
      fontFamily: 'fira-code',
      fontSize: 18,
    })
    expect(editorTheme.value).toBe('default')

    clearEditorPreview()
    expect(editorPreview.value).toBeNull()
  })
})