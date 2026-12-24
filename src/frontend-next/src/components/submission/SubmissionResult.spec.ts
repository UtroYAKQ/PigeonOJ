import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { describe, expect, it } from 'vitest'

import { i18n } from '@/i18n'
import type { Submission, SubmissionStatus } from '@/types'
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
  const verdicts: SubmissionStatus[] = [
    'pending', 'judging', 'accepted', 'wrong_answer', 'time_limit_exceeded',
    'memory_limit_exceeded', 'output_limit_exceeded', 'runtime_error',
    'compile_error', 'system_error',
  ]

  it.each(verdicts)('keeps the %s verdict first with language and personal practice badges on the metadata row', async (status) => {
    const { host, unmount } = await mount({
      ...submissionWith('IOI'), status, context_type: 'personal', problem_title: '练习标题',
    })
    try {
      const verdict = Array.from(host.querySelectorAll('span')).find((node) =>
        node.classList.contains('tracking-tight') && node.textContent?.trim() === translate(`problems.status.${status}`),
      )
      expect(verdict?.parentElement?.firstElementChild).toBe(verdict)
      const language = verdict?.nextElementSibling
      const context = language?.nextElementSibling
      expect(host.querySelector('h2')?.textContent?.trim()).toBe('练习标题')
      expect(context?.textContent?.trim()).toBe(translate('admin.submissions.scopePersonal'))
      expect(context?.classList.contains('bg-sky-500/10')).toBe(true)
      expect(language?.textContent?.trim()).toBe('python3.12')
      expect(language?.classList.contains('bg-muted')).toBe(true)
      expect(language?.classList.contains('bg-sky-500/10')).toBe(false)
    } finally {
      unmount()
    }
  })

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

it.each(['记录时的题目标题', null])('shows the plain own-result title or safe placeholder without a lock decoration: %s', async (title) => {
  const { host, unmount } = await mount({
    ...submissionWith('IOI'), locked: true, problem_title: title,
  })
  try {
    const heading = host.querySelector('h2')
    expect(heading?.textContent?.trim()).toBe(title ?? translate('wrongBook.locked'))
    expect(heading?.querySelector('svg, [data-state], [aria-label]')).toBeNull()
    expect(heading?.classList.contains('font-medium')).toBe(true)
    expect(heading?.classList.contains('text-muted-foreground')).toBe(false)
    expect(heading?.querySelector('a,button')).toBeNull()
    expect(host.textContent).toContain(translate('problems.submission.submittedCode'))
  } finally {
    unmount()
  }
})


it.each(['global', 'team', 'org', 'personal'] as const)('renders the authorized %s title from the response', async (context_type) => {
  const { host, unmount } = await mount({
    ...submissionWith('ACM'), context_type, locked: false, problem_title: '题目标题',
  })
  try {
    const heading = host.querySelector('h2')
    expect(heading?.textContent?.trim()).toBe('题目标题')
    expect(heading?.querySelector('[aria-label="' + translate('wrongBook.locked') + '"]')).toBeNull()
    expect(heading?.querySelector('a,button')).toBeNull()
  } finally {
    unmount()
  }
})

it.each([null, undefined])('uses the safe placeholder for an absent title even if an older response omitted locked: %s', async (problem_title) => {
  const { host, unmount } = await mount({ ...submissionWith('ACM'), problem_title })
  try {
    const heading = host.querySelector('h2')
    expect(heading?.textContent?.trim()).toBe(translate('wrongBook.locked'))
    expect(heading?.querySelector('svg, [data-state], [aria-label]')).toBeNull()
    expect(heading?.classList.contains('font-medium')).toBe(true)
    expect(heading?.classList.contains('text-muted-foreground')).toBe(false)
    expect(host.textContent).toContain(translate('problems.submission.submittedCode'))
  } finally {
    unmount()
  }
})
