import { createPinia, setActivePinia } from 'pinia'
import { EditorState } from '@codemirror/state'
import { syntaxTree } from '@codemirror/language'
import { beforeEach, describe, expect, it } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'

import { choices } from '@/constants/languages'
import { languageExtension } from '@/editor/languages'
import type { ProblemLanguage } from '@/types'

import { useCodeDraft } from './useCodeDraft'

describe('PHP CLI problem editor', () => {
  beforeEach(() => {
    localStorage.clear()
    window.sessionStorage.clear()
    setActivePinia(createPinia())
  })

  it('includes PHP by default without widening SQLite-only or custom scopes', () => {
    expect(choices()).toEqual(['cpp17', 'python3.12', 'java21', 'php8.3'])
    expect(choices('sql')).toEqual(['sqlite'])
    expect(choices(['cpp17', 'java21'])).toEqual(['cpp17', 'java21'])
  })

  it('parses a complete CLI script as PHP', async () => {
    const doc = '<?php $sum = 1 + 2; echo $sum;'
    const state = EditorState.create({ doc, extensions: [await languageExtension('php8.3')] })
    const tree = syntaxTree(state).toString()
    expect(tree).toContain('EchoStatement')
    expect(tree).not.toContain('⚠')
  })

  it('restores a fresh PHP-only problem with an empty editor', () => {
    const scope = effectScope()
    try {
      const code = ref('previous problem')
      const language = ref<ProblemLanguage>('cpp17')
      const drafts = scope.run(() => useCodeDraft({ problemId: () => 'php-only', code, language }))!
      drafts.restore(['php8.3'])
      expect(language.value).toBe('php8.3')
      expect(code.value).toBe('')
    } finally {
      scope.stop()
    }
  })

  it.each(['echo 1;', '<?php\necho 1;\n'])('starts blank and restores the saved PHP draft %j verbatim', async (savedCode) => {
    const scope = effectScope()
    try {
      const code = ref('')
      const language = ref<ProblemLanguage>('cpp17')
      const drafts = scope.run(() => useCodeDraft({ problemId: () => 'php-demo', code, language }))!
      drafts.restore(['php8.3', 'cpp17'])
      await nextTick()
      language.value = 'php8.3'
      await nextTick()
      expect(code.value).toBe('')
      code.value = savedCode
      language.value = 'cpp17'
      await nextTick()
      language.value = 'php8.3'
      await nextTick()
      expect(code.value).toBe(savedCode)
      drafts.restore(['php8.3'])
      expect(code.value).toBe(savedCode)
    } finally {
      scope.stop()
    }
  })
})
