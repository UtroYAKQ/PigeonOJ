import { createApp, nextTick } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { push } = vi.hoisted(() => ({ push: vi.fn() }))

vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/utils/feedback', () => ({
  message: { warning: vi.fn(), success: vi.fn(), error: vi.fn() },
}))
vi.mock('@/api/auth', () => ({
  sendEmailCode: vi.fn(),
  resetPassword: vi.fn(),
}))
vi.mock('@/components/auth/AuthLayout.vue', () => ({
  default: { props: ['title'], template: '<div><slot /></div>' },
}))
vi.mock('@/components/auth/PasswordField.vue', () => ({
  default: {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template:
      '<input class="password-field" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
}))
vi.mock('@/components/common/EmailCodeInput.vue', () => ({
  default: {
    props: ['email', 'action', 'code'],
    emits: ['update:code', 'enter'],
    template:
      '<input class="code-input" :value="code" @input="$emit(\'update:code\', $event.target.value)" />',
  },
}))
vi.mock('@/components/ui/input', () => ({
  Input: {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template:
      '<input class="ui-input" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
}))
vi.mock('@/components/ui/label', () => ({ Label: { template: '<label><slot /></label>' } }))
vi.mock('@/components/ui/button', () => ({
  Button: { props: ['disabled'], template: '<button type="submit"><slot /></button>' },
}))

import { resetPassword } from '@/api/auth'
import { message } from '@/utils/feedback'
import ForgotPasswordView from './ForgotPasswordView.vue'

function setValue(el: HTMLInputElement, value: string): void {
  el.value = value
  el.dispatchEvent(new Event('input'))
}

async function mountView(): Promise<{ host: HTMLDivElement; unmount: () => void }> {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(ForgotPasswordView)
  app.mount(host)
  await nextTick()
  return { host, unmount: () => app.unmount() }
}

describe('ForgotPasswordView', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
    push.mockClear()
    vi.clearAllMocks()
    vi.mocked(resetPassword).mockResolvedValue(null)
  })

  it('提交合法表单后调用重置接口并跳回登录页', async () => {
    const { host, unmount } = await mountView()

    setValue(host.querySelector('.ui-input') as HTMLInputElement, 'user@pigeonoj.dev')
    setValue(host.querySelector('.code-input') as HTMLInputElement, '123456')
    const passwords = host.querySelectorAll('.password-field')
    setValue(passwords[0] as HTMLInputElement, 'Reset@123')
    setValue(passwords[1] as HTMLInputElement, 'Reset@123')
    await nextTick()

    host.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }))
    await vi.waitFor(() => expect(resetPassword).toHaveBeenCalled())

    expect(vi.mocked(resetPassword).mock.calls[0]![0]).toEqual({
      email: 'user@pigeonoj.dev',
      code: '123456',
      new_password: 'Reset@123',
    })
    expect(push).toHaveBeenCalledWith('/login')

    unmount()
  })

  it('两次密码不一致时提示且不调用接口', async () => {
    const { host, unmount } = await mountView()

    setValue(host.querySelector('.ui-input') as HTMLInputElement, 'user@pigeonoj.dev')
    setValue(host.querySelector('.code-input') as HTMLInputElement, '123456')
    const passwords = host.querySelectorAll('.password-field')
    setValue(passwords[0] as HTMLInputElement, 'Reset@123')
    setValue(passwords[1] as HTMLInputElement, 'Reset@456')
    await nextTick()

    host.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }))
    await nextTick()

    expect(resetPassword).not.toHaveBeenCalled()
    expect(vi.mocked(message.warning)).toHaveBeenCalledWith('auth.passwordMismatch')

    unmount()
  })

  it('接受 NFC 等价的确认密码，同时向后端提交原文', async () => {
    const { host, unmount } = await mountView()
    setValue(host.querySelector('.ui-input') as HTMLInputElement, 'user@pigeonoj.dev')
    setValue(host.querySelector('.code-input') as HTMLInputElement, '123456')
    const passwords = host.querySelectorAll('.password-field')
    setValue(passwords[0] as HTMLInputElement, '中文密码五e\u0301')
    setValue(passwords[1] as HTMLInputElement, '中文密码五é')
    await nextTick()
    host.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }))
    await vi.waitFor(() => expect(resetPassword).toHaveBeenCalledWith({
      email: 'user@pigeonoj.dev',
      code: '123456',
      new_password: '中文密码五e\u0301',
    }))
    unmount()
  })
})