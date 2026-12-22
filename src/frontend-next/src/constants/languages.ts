import type { LanguageScope, ProblemLanguage } from '@/types'

/** 判题语言选项（docs/architecture.md 领域约定）：详情页与验题面板共用 */
export const languageOptions: Array<{ label: string; value: ProblemLanguage }> = [
  { label: 'C++17', value: 'cpp17' },
  { label: 'Python 3.12', value: 'python3.12' },
  { label: 'Java 21', value: 'java21' },
  { label: 'SQLite', value: 'sqlite' },
  { label: 'PHP 8.3', value: 'php8.3' },
]

export function starterCode(language: ProblemLanguage): string {
  return language === 'php8.3' ? '<?php\n' : ''
}

export function choices(scope: LanguageScope = 'default'): ProblemLanguage[] {
  if (Array.isArray(scope)) return scope
  return scope === 'sql' ? ['sqlite'] : ['cpp17', 'python3.12', 'java21', 'php8.3']
}
