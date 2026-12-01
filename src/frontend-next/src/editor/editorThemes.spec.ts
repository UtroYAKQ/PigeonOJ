import { describe, expect, it } from 'vitest'

import { EDITOR_THEME_OPTIONS } from './editorThemeOptions'
import { EDITOR_THEME_EXTENSIONS } from './editorThemes'

describe('editor theme registry', () => {
  it('每个非默认主题都注册了明暗两套扩展', () => {
    const values = EDITOR_THEME_OPTIONS.map((option) => option.value).filter(
      (value) => value !== 'default',
    )

    expect(Object.keys(EDITOR_THEME_EXTENSIONS).sort()).toEqual([...values].sort())
    for (const extensions of Object.values(EDITOR_THEME_EXTENSIONS)) {
      expect(extensions.light).toBeTruthy()
      expect(extensions.dark).toBeTruthy()
    }
  })
})