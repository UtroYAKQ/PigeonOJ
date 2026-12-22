import type { Extension } from '@codemirror/state'
import { cpp } from '@codemirror/lang-cpp'
import { sql, SQLite } from '@codemirror/lang-sql'
import { java } from '@codemirror/lang-java'
import { php } from '@codemirror/lang-php'
import { python } from '@codemirror/lang-python'

import type { ProblemLanguage } from '@/types'

export function languageExtension(language: ProblemLanguage): Extension {
  if (language === 'cpp17') return cpp()
  if (language === 'python3.12') return python()
  if (language === 'php8.3') return php({ baseLanguage: null })
  if (language === 'sqlite') return sql({ dialect: SQLite })
  return java()
}