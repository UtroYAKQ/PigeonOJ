import { createApp, h } from 'vue'
import { describe, expect, it } from 'vitest'

import { i18n } from '@/i18n'
import type { Submission } from '@/types'
import SubmissionResult from './SubmissionResult.vue'

const scoreLabel = (i18n.global as unknown as { t: (key: string) => string }).t(
  'problems.submission.score',
)

function submissionWith(rule: 'ACM' | 'IOI'): Submission {
  return {
    id: 's1',
    status: 'accepted',
    rule_type: rule,
    language: 'python3.12',
    score: 100,
    time_used_ms: 10,
    memory_used_kb: 1024,
    code: 'print(1)',
    cases: [
      {
        id: 'c1',
        case_name: '1',
        status: 'accepted',
        time_used_ms: 5,
        memory_used_kb: 512,
        score: 10,
        output: null,
      },
    ],
  }
}

function mount(submission: Submission) {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({ render: () => h(SubmissionResult, { submission }) })
  app.use(i18n)
  app.mount(host)
  return {
    host,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('SubmissionResult score display', () => {
  it('hides score tiles and case score column for ACM', () => {
    const { host, unmount } = mount(submissionWith('ACM'))

    expect(host.textContent ?? '').not.toContain(scoreLabel)
    expect(host.textContent ?? '').toContain('10')
    unmount()
  })

  it('keeps score for IOI', () => {
    const { host, unmount } = mount(submissionWith('IOI'))

    expect(host.textContent ?? '').toContain(scoreLabel)
    expect(host.textContent ?? '').toContain('100')
    unmount()
  })
})