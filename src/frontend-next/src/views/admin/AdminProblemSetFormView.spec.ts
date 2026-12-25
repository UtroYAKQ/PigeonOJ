import { createApp, nextTick } from 'vue'
import { expect, it, vi } from 'vitest'

const { getDetail, update, navigate } = vi.hoisted(() => ({
  getDetail: vi.fn(), update: vi.fn(), navigate: vi.fn(),
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'set-1' } }),
  useRouter: () => ({ push: navigate, replace: navigate }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/problemSets', () => ({ getProblemSet: getDetail, updateProblemSet: update, createProblemSet: vi.fn() }))
vi.mock('@/components/common/MarkdownEditor.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/utils/feedback', () => ({ message: { warning: vi.fn(), error: vi.fn(), success: vi.fn() } }))
import AdminProblemSetFormView from './AdminProblemSetFormView.vue'

const authorized = { title: 'Original', description: '', visibility: 'public', can_manage: true }

it('keeps cancel while loading; save appears only after authorization and stays disabled until dirty', async () => {
  let release!: (value: typeof authorized) => void
  getDetail.mockReturnValueOnce(new Promise((resolve) => { release = resolve }))
  let finish!: () => void
  update.mockReturnValueOnce(new Promise<void>((resolve) => { finish = resolve }))
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(AdminProblemSetFormView)
  app.mount(host)
  const save = () => host.querySelector<HTMLButtonElement>('header button[type=submit]')
  const cancel = () => host.querySelector<HTMLButtonElement>('header button[type=button]')!
  try {
    expect(save()).toBeNull()
    expect(cancel().disabled).toBe(false)
    release(authorized)
    await vi.waitFor(() => expect(save()?.disabled).toBe(true))
    const input = host.querySelector<HTMLInputElement>('#problem-set-title')!
    function title(value: string) {
      input.value = value
      input.dispatchEvent(new Event('input'))
      return nextTick()
    }
    await title('Changed')
    expect(save()?.disabled).toBe(false)
    await title(' Original ')
    expect(save()?.disabled).toBe(true)
    await title('Changed again')
    expect(save()?.form).toBe(host.querySelector('form'))
    save()?.click()
    await nextTick()
    expect(save()?.disabled).toBe(true)
    expect(cancel().disabled).toBe(true)
    save()?.click()
    expect(update).toHaveBeenCalledExactlyOnceWith('set-1', {
      title: 'Changed again', description: '', visibility: 'public',
    })
    finish()
    await vi.waitFor(() => expect(navigate).toHaveBeenCalledWith('/admin/problem-sets/set-1'))
  } finally {
    app.unmount()
    host.remove()
  }
})

it('does not expose the save operation to a user without management rights', async () => {
  getDetail.mockResolvedValueOnce({ ...authorized, can_manage: false })
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(AdminProblemSetFormView)
  app.mount(host)
  try {
    await vi.waitFor(() => expect(navigate).toHaveBeenCalledWith('/admin/problem-sets'))
    expect(host.querySelector('header button[type=submit]')).toBeNull()
    expect(host.querySelector('form')).toBeNull()
  } finally {
    app.unmount()
    host.remove()
  }
})
