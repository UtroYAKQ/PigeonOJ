import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { describe, expect, it, vi } from 'vitest'
import { TooltipProvider } from '@/components/ui/tooltip'
import PlazaPostCard from './PlazaPostCard.vue'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))

const post = {
  id: 'post1',
  title: 'A long post title',
  description_excerpt: 'Original excerpt',
  author: { id: 'author1', nickname: 'Post author' },
  updated_at: '2026-12-18T00:00:00Z',
  created_at: '2026-12-17T00:00:00Z',
  status: 'published' as const,
}

describe('plaza post card', () => {
  it('only links the avatar and nickname, and does not attach content hover previews', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/plaza', component: {} }, { path: '/users/:id', component: {} }],
    })
    await router.push('/plaza')
    const host = document.createElement('div')
    document.body.append(host)
    const open = vi.fn()
    const app = createApp({
      render: () => h(TooltipProvider, null, () => h(PlazaPostCard, { share: post, onOpen: open })),
    })
    app.use(router).mount(host)
    try {
      const links = Array.from(host.querySelectorAll('a'))
      expect(links.map((link) => link.getAttribute('href'))).toEqual(['/users/author1', '/users/author1'])
      const avatar = links[0]!
      const name = links[1]!
      expect(avatar.textContent?.trim()).not.toContain(post.author.nickname)
      expect(name.textContent?.trim()).toBe(post.author.nickname)
      expect(avatar.parentElement).toBe(name.parentElement)
      const card = host.querySelector<HTMLElement>('[role="button"]')!
      const authorRow = avatar.parentElement!
      authorRow.click()
      host.querySelector('h3')!.click()
      expect(open).toHaveBeenCalledTimes(2)
      expect(router.currentRoute.value.path).toBe('/plaza')
      expect(card.querySelector('[data-slot="tooltip-trigger"]')).toBeNull()
      expect(card.querySelector('[title]')).toBeNull()
      avatar.click()
      await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/users/author1'))
      await router.push('/plaza')
      name.click()
      await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/users/author1'))
      expect(open).toHaveBeenCalledTimes(2)
      for (const key of ['Enter', ' ']) {
        name.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
      }
      expect(open).toHaveBeenCalledTimes(2)
      card.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
      expect(open).toHaveBeenCalledTimes(3)
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
