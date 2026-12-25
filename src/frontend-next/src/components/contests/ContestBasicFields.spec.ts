import { createApp, h, nextTick, reactive } from 'vue'
import { describe, expect, it } from 'vitest'

import { i18n } from '@/i18n'
import { TooltipProvider } from '@/components/ui/tooltip'
import ContestBasicFields from './ContestBasicFields.vue'
import { createContestBasicForm } from './contest-form'

function mount(props: Record<string, unknown>) {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
    render: () => h(TooltipProvider, () => h(ContestBasicFields, props as never)),
  })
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

function text(key: string): string {
  return (i18n.global as unknown as { t: (key: string) => string }).t(key)
}

describe('ContestBasicFields', () => {
  it('renders all four time points including registration start', () => {
    const { host, unmount } = mount({ form: createContestBasicForm() })

    // 四个时间点 + 封榜时间
    expect(host.querySelectorAll('input[type="datetime-local"]')).toHaveLength(5)
    expect(host.querySelector('#contest-regStart')).not.toBeNull()
    const content = host.textContent ?? ''
    expect(content).toContain(text('contests.list.regStartTime'))
    expect(content).toContain(text('contests.list.regEndTime'))
    expect(content).toContain(text('contests.list.logo'))
    expect(content).toContain(text('contests.list.freezeAt'))

    unmount()
  })

  it.each([false, true])('keeps long contest descriptions bounded in editing and preview (team: %s)', async (team) => {
    const form = createContestBasicForm()
    form.description = Array.from({ length: 40 }, (_, i) => `## Section ${i + 1}\n\nContest description $x^2$.`).join('\n\n')
    const { host, unmount } = mount({ form, showLogo: !team, showFreeze: !team })
    try {
      const editor = host.querySelector('textarea')!
      expect(editor.style.height).toBe('320px')
      expect(editor.classList.contains('resize-none')).toBe(true)
      const toggle = host.querySelector<HTMLButtonElement>(`button[aria-label="${text('editor.preview')}"]`)!
      toggle.click()
      await nextTick()
      const preview = host.querySelector('.markdown')?.parentElement
      expect(preview?.style.height).toBe('320px')
      expect(preview?.classList.contains('overflow-auto')).toBe(true)
      expect(preview?.textContent).toContain('Section 40')
      toggle.click()
      await nextTick()
      expect(editor.value).toBe(form.description)
      expect(editor.style.height).toBe('320px')
    } finally {
      unmount()
    }
  })

  it('hides logo and freeze fields in team mode', () => {
    const { host, unmount } = mount({
      form: createContestBasicForm(),
      idPrefix: 'team-contest',
      showLogo: false,
      showFreeze: false,
    })

    expect(host.querySelectorAll('input[type="datetime-local"]')).toHaveLength(4)
    expect(host.querySelector('#team-contest-regStart')).not.toBeNull()
    const content = host.textContent ?? ''
    expect(content).toContain(text('contests.list.regStartTime'))
    expect(content).not.toContain(text('contests.list.logo'))
    expect(content).not.toContain(text('contests.list.freezeAt'))

    unmount()
  })
})
describe('registration window auto fill', () => {
  const HOUR = 60 * 60 * 1000

  async function mountWithForm() {
    const form = reactive(createContestBasicForm())
    const mounted = mount({ form })
    return { form, ...mounted }
  }

  it('fills registration window once contest start and end are set', async () => {
    const { form, unmount } = await mountWithForm()
    const start = Date.now() + HOUR
    const end = start + HOUR

    form.start = start
    form.end = end
    await nextTick()

    expect(form.regStart).not.toBeNull()
    expect(form.regEnd).toBe(end)

    unmount()
  })

  it('does not overwrite registration times already filled', async () => {
    const { form, unmount } = await mountWithForm()
    const filledRegStart = Date.now()
    const filledRegEnd = Date.now() + HOUR / 2

    form.regStart = filledRegStart
    form.regEnd = filledRegEnd
    form.start = Date.now() + HOUR
    form.end = Date.now() + 2 * HOUR
    await nextTick()

    expect(form.regStart).toBe(filledRegStart)
    expect(form.regEnd).toBe(filledRegEnd)

    unmount()
  })

  it('keeps the auto-filled registration end in sync with contest end', async () => {
    const { form, unmount } = await mountWithForm()
    const start = Date.now() + HOUR
    const end = start + HOUR

    form.start = start
    form.end = end
    await nextTick()
    expect(form.regEnd).toBe(end)

    const nextEnd = end + HOUR
    form.end = nextEnd
    await nextTick()
    expect(form.regEnd).toBe(nextEnd)

    unmount()
  })

  it('stops syncing once the user edits registration end', async () => {
    const { form, unmount } = await mountWithForm()
    const start = Date.now() + HOUR
    const end = start + HOUR

    form.start = start
    form.end = end
    await nextTick()

    const manualRegEnd = end - 10 * 60 * 1000
    form.regEnd = manualRegEnd
    form.end = end + HOUR
    await nextTick()

    expect(form.regEnd).toBe(manualRegEnd)

    unmount()
  })
})