import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { describe, expect, it } from 'vitest'

import { i18n } from '@/i18n'
import type { Submission } from '@/types'
import SubmissionResult from './SubmissionResult.vue'

const translate = (key: string) => (i18n.global as unknown as { t: (key: string) => string }).t(key)

const scoreLabel = translate('problems.submission.score')
const submitterLabel = translate('problems.submission.submitter')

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

async function mount(submission: Submission) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: {} },
      { path: '/users/:id', name: 'user-public-profile', component: {} },
    ],
  })
  await router.push('/')
  await router.isReady()
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({ render: () => h(SubmissionResult, { submission }) })
  app.use(i18n).use(router)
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
  it('hides score tiles and case score column for ACM', async () => {
    const { host, unmount } = await mount(submissionWith('ACM'))

    expect(host.textContent ?? '').not.toContain(scoreLabel)
    expect(host.textContent ?? '').toContain('10')
    unmount()
  })

  it('keeps score for IOI', async () => {
    const { host, unmount } = await mount(submissionWith('IOI'))

    expect(host.textContent ?? '').toContain(scoreLabel)
    expect(host.textContent ?? '').toContain('100')
    unmount()
  })

  it('shows submitter profile link when nickname is present', async () => {
    const { host, unmount } = await mount({
      ...submissionWith('IOI'),
      user_id: 'u1',
      nickname: 'Alice',
    })

    const link = host.querySelector('a[aria-label="Alice"]')
    expect(link?.getAttribute('href')).toBe('/users/u1')
    expect(host.textContent ?? '').toContain(submitterLabel)
    unmount()
  })

  it('hides submitter row when nickname is missing', async () => {
    const { host, unmount } = await mount(submissionWith('IOI'))

    expect(host.querySelector('a')).toBeNull()
    expect(host.textContent ?? '').not.toContain(submitterLabel)
    unmount()
  })
})


describe('submission context', () => {
  it('marks pre-contest tests separately from official results', async () => {
    const { host, unmount } = await mount({ ...submissionWith('ACM'), contest_phase: 'pre' })
    expect(host.textContent).toContain(translate('teams.hw.pre'))
    expect(host.textContent).not.toContain(translate('teams.hw.official'))
    unmount()
  })

  it('marks late homework and keeps the score visible', async () => {
    const { host, unmount } = await mount({
      ...submissionWith('IOI'), rule_type: null, submit_type: 'homework', is_late: true,
    })
    expect(host.textContent).toContain(translate('teams.hw.title'))
    expect(host.textContent).toContain(translate('teams.hw.late'))
    expect(host.textContent).toContain(scoreLabel)
    unmount()
  })
})
