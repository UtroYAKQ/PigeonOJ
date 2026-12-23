import { EditorState } from '@codemirror/state'
import { language } from '@codemirror/language'
import { expect, it } from 'vitest'
import { languageExtension } from './languages'

it.each(['cpp17', 'java21', 'php8.3', 'python3.12', 'sqlite'] as const)('loads %s syntax', async (id) => {
  const state = EditorState.create({ extensions: [await languageExtension(id)] })
  expect(state.facet(language)).toBeTruthy()
})
