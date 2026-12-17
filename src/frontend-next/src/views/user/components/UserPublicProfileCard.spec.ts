import { createApp, h, nextTick, ref } from 'vue'
import { expect, it } from 'vitest'

import { i18n } from '@/i18n'
import type { UserPublicProfile } from '@/types'
import UserPublicProfileCard from './UserPublicProfileCard.vue'

it('renders affiliation as plain text and omits it after clearing', async () => {
  const affiliation = '<em>青岚大学</em>'
  const profile = ref<UserPublicProfile>({
    id: 'u1',
    nickname: '星河同学',
    avatar_url: null,
    signature: '在题海中练习',
    affiliation,
    created_at: '2026-01-01T00:00:00Z',
    followers_count: 0,
    following_count: 0,
    is_following: false,
    is_followed_by: false,
    is_self: true,
  })
  const host = document.createElement('div')
  const app = createApp({ render: () => h(UserPublicProfileCard, { profile: profile.value }) }).use(
    i18n,
  )
  app.mount(host)
  try {
    expect(host.textContent).toContain(affiliation)
    expect(host.querySelector('em')).toBeNull()
    profile.value = { ...profile.value, affiliation: null }
    await nextTick()
    expect(host.textContent).not.toContain('青岚大学')
    expect(host.textContent).toContain(profile.value.signature)
  } finally {
    app.unmount()
  }
})
