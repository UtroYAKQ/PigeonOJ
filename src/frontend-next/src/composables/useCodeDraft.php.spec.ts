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
    setActivePinia(createPinia())
  })

  it('does not expand legacy scopes and parses a complete CLI script as PHP', () => {
    expect(choices()).toEqual(['cpp17', 'python3.12', 'java21'])
    expect(choices('sql')).toEqual(['sqlite'])
    const doc = '<?php $sum = 1 + 2; echo $sum;'
    const state = EditorState.create({ doc, extensions: [languageExtension('php8.3')] })
    const tree = syntaxTree(state).toString()
    expect(tree).toContain('EchoStatement')
    expect(tree).not.toContain('⚠')
  })

  it('starts new PHP drafts with the opening tag but preserves intentionally empty drafts', async () => {
    const scope = effectScope()
    try {
      const code = ref('')
      const language = ref<ProblemLanguage>('cpp17')
      const drafts = scope.run(() => useCodeDraft({ problemId: () => 'php-demo', code, language }))!
      drafts.restore(['php8.3', 'cpp17'])
      await nextTick()
      language.value = 'php8.3'
      await nextTick()
      expect(code.value).toBe('<?php\n')
      code.value = ''
      language.value = 'cpp17'
      await nextTick()
      language.value = 'php8.3'
      await nextTick()
      expect(code.value).toBe('')
      drafts.restore(['php8.3'])
      expect(code.value).toBe('')
    } finally {
      scope.stop()
    }
  })
})
