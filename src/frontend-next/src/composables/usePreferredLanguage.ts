import { languageOptions } from '@/constants/languages'
import type { ProblemLanguage } from '@/types'

/**
 * 用户语言偏好：存浏览器 localStorage，跨题目 / 刷新后仍沿用上次选择的语言。
 * 题目内的草稿 meta 优先（同一题切过语言以该题为准），无 meta 时回落到这里。
 */
const PREFERRED_LANGUAGE_KEY = 'pigeonoj.preferredLanguage'
const FALLBACK_LANGUAGE: ProblemLanguage = 'cpp17'

function isProblemLanguage(value: unknown): value is ProblemLanguage {
  return languageOptions.some((option) => option.value === value)
}

export function readPreferredLanguage(): ProblemLanguage {
  try {
    const value = localStorage.getItem(PREFERRED_LANGUAGE_KEY)
    return isProblemLanguage(value) ? value : FALLBACK_LANGUAGE
  } catch {
    return FALLBACK_LANGUAGE
  }
}

export function savePreferredLanguage(language: ProblemLanguage): void {
  try {
    localStorage.setItem(PREFERRED_LANGUAGE_KEY, language)
  } catch {
    // 配额 / 隐私模式：静默降级为不持久化
  }
}