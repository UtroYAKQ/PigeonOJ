import { createApp, defineComponent, h, nextTick, ref, type Ref } from 'vue'
import { createMemoryHistory, createRouter, RouterView, useRoute } from 'vue-router'
import { describe, expect, it } from 'vitest'
import { provideNavigationCrumbTitles, useNavigationCrumbTitle } from './navigationCrumbTitles'

describe('route-scoped authorized breadcrumb title registry', () => {
  it('retains a real parent only within its ancestry and rejects stale account/context results', async () => {
    const account = ref('user1')
    const sources: Ref<string | null>[] = []
    const result = () => sources.at(-1)!
    let titles: ReadonlyMap<string, string>
    const page = defineComponent({
      setup() {
        const source = ref<string | null>(null)
        sources.push(source)
        useNavigationCrumbTitle(() => source.value)
        return () => h('div')
      },
    })
    const root = defineComponent({
      setup() {
        titles = provideNavigationCrumbTitles(() => account.value)
        const route = useRoute()
        return () => h(RouterView, { key: route.path })
      },
    })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/contests/:id', component: page },
        { path: '/contests/:cid/problems/:problemId', component: page },
        { path: '/orgs/:orgId/problems/:problemId', component: page },
        { path: '/problems/:problemId', component: page },
      ],
    })
    await router.push('/contests/c')
    await router.isReady()
    const app = createApp(root).use(router)
    const host = document.createElement('div')
    app.mount(host)
    try {
      result().value = 'Authorized contest'
      await nextTick()
      expect(titles!.get('/contests/c')).toBe('Authorized contest')
      // Navigation occurs before a new problem response is published.
      await router.push('/contests/c/problems/p')
      await nextTick()
      // A successful parent may retain its name; no unrelated names present.
      expect(titles!.get('/contests/c')).toBe('Authorized contest')
      expect(titles!.has('/contests/c/problems/p')).toBe(false)
      result().value = 'Authorized problem'
      await nextTick()
      expect(titles!.get('/contests/c/problems/p')).toBe('Authorized problem')
      account.value = 'user2'
      expect(titles!.size).toBe(0)
      result().value = 'Late response from old account'
      await nextTick()
      expect(titles!.size).toBe(0)

      await router.push('/orgs/o/problems/p?scope=org')
      await nextTick()
      result().value = 'Org-authorized title'
      await nextTick()
      expect(titles!.get('/orgs/o/problems/p')).toBe('Org-authorized title')
      await router.push('/orgs/o/problems/p?scope=global')
      expect(titles!.size).toBe(0)
      result().value = 'Late response of previous scope'
      await nextTick()
      expect(titles!.size).toBe(0)
      await router.push('/problems/p')
      await nextTick()
      result().value = 'Public page title'
      await nextTick()
      expect(titles!.get('/problems/p')).toBe('Public page title')
      expect(titles!.has('/orgs/o/problems/p')).toBe(false)

      await router.push('/contests/c?virtual=session1')
      await nextTick()
      result().value = 'Virtual session title'
      await nextTick()
      expect(titles!.get('/contests/c')).toBe('Virtual session title')
      await router.push('/contests/c?virtual=session2')
      expect(titles!.size).toBe(0)
      result().value = 'Late response from first virtual session'
      await nextTick()
      expect(titles!.size).toBe(0)
    } finally {
      app.unmount()
    }
  })
})
