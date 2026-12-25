import { createApp } from 'vue'
import { expect, it, vi } from 'vitest'
import { closeConfirm, confirmDialog, confirmState, releaseClosedConfirm } from '@/utils/feedback'
import { i18n, setLocale } from '@/i18n'
import ConfirmDialogHost from './ConfirmDialogHost.vue'

it('uses the shared viewport-centered confirmation dialog', async () => {
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(ConfirmDialogHost).use(i18n)
  app.mount(host)
  try {
    const confirmed = confirmDialog({ title: 'Confirm', content: 'Confirm action?', negativeText: 'Cancel' })
    await vi.waitFor(() => expect(document.body.querySelector('[role="alertdialog"]')).not.toBeNull())
    const modal = document.body.querySelector<HTMLElement>('[role="alertdialog"]')!
    expect(modal.classList.contains('left-1/2')).toBe(true)
    expect(modal.classList.contains('top-1/2')).toBe(true)
    expect(modal.style.left).toBe('')
    const overlay = document.body.querySelector('[data-slot="alert-dialog-overlay"]')!
    expect(overlay.classList.contains('inset-0')).toBe(true)
    modal.querySelector('button')!.click()
    expect(await confirmed).toBe(false)
  } finally {
    closeConfirm(false)
    app.unmount()
    host.remove()
  }
})

it('keeps the current copy during exit but never clears a replacement dialog', async () => {
  const first = confirmDialog({ title: '归档', negativeText: '取消', positiveText: '归档' })
  closeConfirm(false)
  expect(await first).toBe(false)
  expect(confirmState.options?.positiveText).toBe('归档')
  const second = confirmDialog({ title: '移除' })
  releaseClosedConfirm()
  expect(confirmState.options?.title).toBe('移除')
  closeConfirm(true)
  expect(await second).toBe(true)
  releaseClosedConfirm()
  expect(confirmState.options).toBeNull()
})

it.each([
  ['zh-CN', '取消', '确认'],
  ['en-US', 'Cancel', 'Confirm'],
] as const)('uses %s for missing button labels', async (locale, cancel, confirm) => {
  await setLocale(locale)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(ConfirmDialogHost).use(i18n)
  app.mount(host)
  try {
    const result = confirmDialog({ title: 'Sample', content: 'Sample action' })
    await vi.waitFor(() => expect(document.querySelector('[role="alertdialog"]')).not.toBeNull())
    const buttons = document.querySelectorAll<HTMLButtonElement>('[role="alertdialog"] button')
    expect([...buttons].map((b) => b.textContent?.trim())).toEqual([cancel, confirm])
    buttons[1]!.click()
    expect(await result).toBe(true)
    await vi.waitFor(() => expect(confirmState.options).toBeNull())
  } finally {
    closeConfirm(false)
    app.unmount()
    host.remove()
    await setLocale('zh-CN')
  }
})
