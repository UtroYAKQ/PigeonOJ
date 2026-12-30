import { describe, expect, it } from 'vitest'
import { trimMarkdownSource } from './markdownSource'

describe('trimMarkdownSource', () => {
  it('preserves leading ideographic spaces in saved Markdown', () => {
    expect(trimMarkdownSource(' \n\u3000\u3000paragraph \n')).toBe('\u3000\u3000paragraph')
  })
  it('keeps ordinary trimming and blank-value handling', () => {
    expect(trimMarkdownSource('  \nordinary \n')).toBe('ordinary')
    expect(trimMarkdownSource('\u3000 \n\u3000')).toBe('')
  })
})
