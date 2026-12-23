import type { Extension } from '@codemirror/state'
import type { ProblemLanguage } from '@/types'

export async function languageExtension(language: ProblemLanguage): Promise<Extension> {
  if (language === 'cpp17') return (await import('@codemirror/lang-cpp')).cpp()
  if (language === 'python3.12') return (await import('@codemirror/lang-python')).python()
  if (language === 'php8.3') return (await import('@codemirror/lang-php')).php({ baseLanguage: null })
  if (language === 'sqlite') {
    const { sql, SQLite } = await import('@codemirror/lang-sql')
    return sql({ dialect: SQLite })
  }
  return (await import('@codemirror/lang-java')).java()
}
