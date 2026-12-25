import { createApp, h, nextTick, ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import type { SystemConfigItem } from '@/types'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/i18n', () => ({ i18n: { global: { t: (key: string) => key } } }))
vi.mock('@/utils/format', () => ({ formatDateTime: () => 'time' }))

vi.mock('./LanguageRatios.vue', () => ({
  default: { emits: ['saved'], template: '<button @click="$emit(\'saved\')">Edit ratios</button>' },
}))

import ConfigItemRow from './ConfigItemRow.vue'

function config(overrides: Partial<SystemConfigItem>): SystemConfigItem {
  return {
    id: 'cfg-1',
    category: 'site',
    config_key: 'site.name',
    config_value: '',
    description: '',
    updated_by: null,
    updated_at: '2026-01-01T00:00:00Z',
    ...overrides,
  }
}

function mountRow(initial: SystemConfigItem) {
  const item = ref(initial)
  const saving = ref(false)
  const saved: unknown[] = []
  const edited = vi.fn()
  const refreshed = vi.fn()
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({
    setup() {
      return () =>
        h(ConfigItemRow, {
          item: item.value,
          saving: saving.value,
          onSave: (value: unknown) => saved.push(value),
          onEdit: edited,
          onRefresh: refreshed,
        })
    },
  })
  app.mount(host)
  return {
    host,
    item,
    saving,
    saved,
    edited,
    refreshed,
    async flipSaving(active: boolean) {
      saving.value = active
      await nextTick()
    },
    unmount() {
      app.unmount()
      host.remove()
    },
  }
}

describe('ConfigItemRow', () => {
  it('toggles boolean configs inline and reverts the switch when saving fails', async () => {
    const row = mountRow(
      config({ id: 'cfg-bool', config_key: 'site.register_enabled', config_value: true }),
    )
    try {
      const toggle = row.host.querySelector<HTMLButtonElement>('[role=switch]')!
      expect(toggle.getAttribute('data-state')).toBe('checked')
      toggle.click()
      await nextTick()
      expect(toggle.getAttribute('data-state')).toBe('unchecked')
      expect(row.saved).toEqual([false])

      await row.flipSaving(true)
      await row.flipSaving(false)
      expect(toggle.getAttribute('data-state')).toBe('checked')
    } finally {
      row.unmount()
    }
  })

  it('saves number inputs on blur, ignores empty values, and resets on Escape', async () => {
    const row = mountRow(
      config({
        id: 'cfg-number',
        category: 'auth_email',
        config_key: 'email.code.expire_seconds',
        config_value: 600,
      }),
    )
    try {
      const input = row.host.querySelector<HTMLInputElement>('input[type=number]')!
      input.value = '1200'
      input.dispatchEvent(new Event('input'))
      await nextTick()
      input.dispatchEvent(new Event('blur'))
      await nextTick()
      expect(row.saved).toEqual([1200])

      input.value = ''
      input.dispatchEvent(new Event('input'))
      await nextTick()
      input.dispatchEvent(new Event('blur'))
      await nextTick()
      expect(row.saved).toEqual([1200])
      expect(input.value).toBe('600')

      input.value = '900'
      input.dispatchEvent(new Event('input'))
      await nextTick()
      input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
      await nextTick()
      expect(input.value).toBe('600')
      expect(row.saved).toEqual([1200])
    } finally {
      row.unmount()
    }
  })

  it('toggles object switch groups and emits the full updated map', async () => {
    const row = mountRow(
      config({
        id: 'cfg-switches',
        category: 'community',
        config_key: 'community.feature_switches',
        config_value: { solutions: true, comments: false, plaza: true },
      }),
    )
    try {
      const toggles = [...row.host.querySelectorAll<HTMLButtonElement>('[role=checkbox]')]
      expect(toggles.map((toggle) => toggle.getAttribute('aria-label'))).toEqual([
        'config.communityFeatures.solution',
        'config.communityFeatures.comment',
        'config.communityFeatures.post',
      ])
      toggles[1].click()
      await nextTick()
      expect(row.saved).toEqual([{ solutions: true, comments: true, plaza: true }])
    } finally {
      row.unmount()
    }
  })

  it('labels legacy community switches without renaming the saved keys', async () => {
    const row = mountRow(
      config({
        category: 'community',
        config_key: 'community.feature_switches',
        config_value: { post: true, comment: true, solution: false, custom: false },
      }),
    )
    try {
      const toggles = [...row.host.querySelectorAll<HTMLButtonElement>('[role=checkbox]')]
      expect(toggles.map((toggle) => toggle.getAttribute('aria-label'))).toEqual([
        'config.communityFeatures.post',
        'config.communityFeatures.comment',
        'config.communityFeatures.solution',
        'custom',
      ])
      toggles[0].click()
      await nextTick()
      expect(row.saved).toEqual([{ post: false, comment: true, solution: false, custom: false }])
      await row.flipSaving(true)
      expect(toggles.every((toggle) => toggle.disabled)).toBe(true)
    } finally {
      row.unmount()
    }
  })

  it('renders the unified language config as a normal audited row with its specialized editor', () => {
    const row = mountRow(config({
      category: 'sandbox',
      config_key: 'sandbox.languages',
      config_value: { cpp17: { time_ratio: 1, memory_ratio: 1 } },
      description: 'Language execution environment',
      updated_by: 'Real admin',
    }))
    try {
      expect(row.host.textContent).toContain('sandbox.languages')
      expect(row.host.textContent).toContain('Language execution environment')
      expect(row.host.textContent).toContain('Real admin')
      expect(row.host.querySelector('[role=checkbox]')).toBeNull()
      row.host.querySelector('button')!.click()
      expect(row.refreshed).toHaveBeenCalledExactlyOnceWith()
      expect(row.saved).toEqual([])
    } finally {
      row.unmount()
    }
  })

  it('uses dedicated action buttons for logo and multiline template configs', async () => {
    const logoRow = mountRow(
      config({
        id: 'cfg-logo',
        config_key: 'site.logo',
        config_value: '/api/v1/files/site/logo/demo.png',
      }),
    )
    try {
      const button = [...logoRow.host.querySelectorAll('button')].find((el) =>
        el.textContent?.includes('config.changeLogo'),
      )
      expect(button).toBeTruthy()
      button!.click()
      expect(logoRow.edited).toHaveBeenCalledTimes(1)
    } finally {
      logoRow.unmount()
    }

    const templateRow = mountRow(
      config({
        id: 'cfg-template',
        category: 'auth_email',
        config_key: 'email.template.code_html',
        config_value: '<p>{code}</p>',
      }),
    )
    try {
      const button = [...templateRow.host.querySelectorAll('button')].find((el) =>
        el.textContent?.includes('config.editTemplate'),
      )
      expect(button).toBeTruthy()
    } finally {
      templateRow.unmount()
    }
  })
})
