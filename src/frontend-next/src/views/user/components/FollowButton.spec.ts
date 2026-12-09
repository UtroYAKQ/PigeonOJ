import { createApp, nextTick } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/api/users', () => ({
  followUser: vi.fn(),
  unfollowUser: vi.fn(),
}))

import { followUser, unfollowUser } from '@/api/users'
import FollowButton from './FollowButton.vue'

const followState = {
  is_following: true,
  is_followed_by: false,
  followers_count: 1,
  following_count: 0,
}

async function mountButton(props: Record<string, unknown> = {}) {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(FollowButton, {
    userId: 'u1',
    isFollowing: false,
    isFollowedBy: false,
    ...props,
  })
  app.mount(host)
  await nextTick()
  return {
    host,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('FollowButton', () => {
  beforeEach(() => {
    vi.mocked(followUser).mockResolvedValue(followState)
    vi.mocked(unfollowUser).mockResolvedValue({
      ...followState,
      is_following: false,
      followers_count: 0,
    })
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('未关注时点击关注，成功后切换为已关注', async () => {
    const { host, unmount } = await mountButton()
    const button = host.querySelector('button')
    expect(button?.textContent).toContain('social.follow')

    button?.click()
    await vi.waitFor(() => expect(button?.textContent).toContain('social.followingAction'))
    expect(followUser).toHaveBeenCalledWith('u1')
    unmount()
  })

  it('回关展示回关文案，点击后关注', async () => {
    const { host, unmount } = await mountButton({ isFollowedBy: true })
    const button = host.querySelector('button')
    expect(button?.textContent).toContain('social.followBack')

    button?.click()
    await vi.waitFor(() => expect(button?.textContent).toContain('social.followingAction'))
    expect(followUser).toHaveBeenCalledWith('u1')
    unmount()
  })

  it('已关注时点击取关，成功后回到关注', async () => {
    const { host, unmount } = await mountButton({ isFollowing: true })
    const button = host.querySelector('button')
    expect(button?.textContent).toContain('social.followingAction')

    button?.click()
    await vi.waitFor(() => expect(button?.textContent).toContain('social.follow'))
    expect(unfollowUser).toHaveBeenCalledWith('u1')
    unmount()
  })
})
