import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'
import { TooltipProvider } from '@/components/ui/tooltip'
import TeamMemberRow from '@/components/teams/TeamMemberRow.vue'
import SocialUserRow from '@/views/user/components/SocialUserRow.vue'
import type { TeamMemberItem, UserSocialItem } from '@/types'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/views/user/components/FollowButton.vue', () => ({ default: { template: '<button>Follow</button>' } }))

it('leaves membership notes, signatures, and badges outside personal profile links', async () => {
  const member: TeamMemberItem = {
    user_id: 'member', nickname: 'Team member', avatar_url: null, note: 'Team note',
    status: 'active', joined_at: '2026-12-01', is_creator: false, is_admin: false,
  }
  const social: UserSocialItem = {
    id: 'friend', nickname: 'Social user', avatar_url: null, signature: 'User signature',
    followed_at: null, is_following: true, is_followed_by: true, is_self: false,
  }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: {} }, { path: '/users/:id', component: {} }],
  })
  await router.push('/')
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({
    render: () => h(TooltipProvider, null, () => [
      h(TeamMemberRow, { member, isSelf: true }),
      h(SocialUserRow, { item: social }),
    ]),
  })
  app.use(router).mount(host)
  try {
    for (const label of ['Team note', 'User signature', 'teams.members.you', 'social.mutual']) {
      const node = [...host.querySelectorAll<HTMLElement>('span, [data-slot=badge]')].find((el) => el.textContent?.trim() === label)
      expect(node, label).toBeTruthy()
      expect(node?.closest('a')).toBeNull()
      node?.click()
      expect(router.currentRoute.value.path).toBe('/')
    }
    expect([...host.querySelectorAll('a')].map((el) => el.getAttribute('href')))
      .toEqual(['/users/member', '/users/member', '/users/friend', '/users/friend'])
  } finally {
    app.unmount()
    host.remove()
  }
})
