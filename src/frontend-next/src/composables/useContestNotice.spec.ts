import { createApp } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { contestNoticeVersion, markContestNoticeSeen, useContestNotice } from './useContestNotice'

type Detail = {
  announcement: string | null
  announcement_updated_at: string | null
  start_time: string
  end_time: string
  status: 'scheduled' | 'running' | 'finished'
}

const minute = (n: number): number => n * 60 * 1000

function detail(
  announcement: string | null,
  updatedAt: string | null,
  startOffsetMs: number,
  endOffsetMs: number,
): Detail {
  return {
    announcement,
    announcement_updated_at: updatedAt,
    start_time: new Date(Date.now() + startOffsetMs).toISOString(),
    end_time: new Date(Date.now() + endOffsetMs).toISOString(),
    status: startOffsetMs > 0 ? 'scheduled' : endOffsetMs <= 0 ? 'finished' : 'running',
  }
}

describe('useContestNotice', () => {
  let notify!: ReturnType<typeof useContestNotice>
  let fetchDetail: ReturnType<typeof vi.fn>

  function mount(accountId = 'account-1'): () => void {
    fetchDetail = vi.fn()
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({
      setup() {
        notify = useContestNotice({
          enabled: () => true,
          contestId: () => 'contest-1',
          accountId: () => accountId,
          fetchDetail: () => fetchDetail() as Promise<Detail>,
        })
        return () => null
      },
    })
    app.mount(host)
    return () => {
      app.unmount()
      host.remove()
    }
  }

  beforeEach(() => {
    window.localStorage.clear()
    vi.spyOn(document, 'hasFocus').mockReturnValue(true)
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  })
  afterEach(() => vi.restoreAllMocks())

  const seen = (account = 'account-1') => Object.entries(localStorage)
    .filter(([key]) => key.startsWith('pigeonoj.contest-notice-seen.' + account + '.contest-1.'))
    .map(([, value]) => value)

  it('赛中且未读时弹出通知并标记已读', async () => {
    const unmount = mount()
    fetchDetail.mockResolvedValue(detail('B 题数据已修正', 'v1', -minute(1), minute(1)))

    await notify.check()

    expect(notify.open.value).toBe(true)
    expect(notify.content.value).toBe('B 题数据已修正')
    expect(notify.updatedAt.value).toBe('v1')
    expect(seen()).toContain('v1')
    unmount()
  })

  it('赛前不弹出', async () => {
    const unmount = mount()
    fetchDetail.mockResolvedValue(detail('赛前公告', 'v1', minute(1), minute(2)))

    await notify.check()

    expect(notify.open.value).toBe(false)
    unmount()
  })

  it('赛前从主页看过的同版本开赛后不弹，新版本仍弹', async () => {
    const unmount = mount()
    try {
      const prior = detail('赛前公告', 'v1', minute(1), minute(2))
      markContestNoticeSeen('account-1', 'contest-1', contestNoticeVersion(prior.announcement, prior.announcement_updated_at)!)
      fetchDetail.mockResolvedValue({ ...prior, status: 'running' })
      await notify.check()
      expect(notify.open.value).toBe(false)
      fetchDetail.mockResolvedValue({ ...prior, status: 'running', announcement: '新公告', announcement_updated_at: 'v2' })
      await notify.check()
      expect(notify.open.value).toBe(true)
      expect(notify.content.value).toBe('新公告')
    } finally { unmount() }
  })

  it('赛前未浏览公告则开赛后继续提示', async () => {
    const unmount = mount()
    try {
      const prior = detail('赛前公告', 'v1', minute(1), minute(2))
      fetchDetail.mockResolvedValue(prior)
      await notify.check()
      expect(seen()).toEqual([])
      fetchDetail.mockResolvedValue({ ...prior, status: 'running' })
      await notify.check()
      expect(notify.open.value).toBe(true)
    } finally { unmount() }
  })

  it('赛后不弹出', async () => {
    const unmount = mount()
    fetchDetail.mockResolvedValue(detail('赛后公告', 'v1', -minute(2), -minute(1)))

    await notify.check()

    expect(notify.open.value).toBe(false)
    unmount()
  })

  it('设备时钟显示赛后，但服务器仍判定赛中时照常弹出', async () => {
    const unmount = mount()
    fetchDetail.mockResolvedValue({ ...detail('赛中公告', 'v1', -minute(3), -minute(2)), status: 'running' })
    await notify.check()
    expect(notify.open.value).toBe(true)
    unmount()
  })

  it('已读版本不再重复弹出', async () => {
    const unmount = mount()
    markContestNoticeSeen('account-1', 'contest-1', 'v1')
    fetchDetail.mockResolvedValue(detail('旧公告', 'v1', -minute(1), minute(1)))

    await notify.check()

    expect(notify.open.value).toBe(false)
    unmount()
  })

  it('公告更新后再次弹出', async () => {
    const unmount = mount()
    fetchDetail.mockResolvedValue(detail('第一版', 'v1', -minute(1), minute(1)))
    await notify.check()
    expect(notify.open.value).toBe(true)

    notify.open.value = false
    fetchDetail.mockResolvedValue(detail('第二版', 'v2', -minute(1), minute(1)))
    await notify.check()

    expect(notify.open.value).toBe(true)
    expect(notify.content.value).toBe('第二版')
    unmount()
  })

  it('无公告内容时不弹出', async () => {
    const unmount = mount()
    fetchDetail.mockResolvedValue(detail(null, null, -minute(1), minute(1)))

    await notify.check()

    expect(notify.open.value).toBe(false)
    unmount()
  })
  it('does not fetch or mark in a background tab, including visibility loss during fetch', async () => {
    const unmount = mount()
    try {
      const visibility = vi.mocked(Object.getOwnPropertyDescriptor(document, 'visibilityState')!.get!)
      visibility.mockReturnValue('hidden')
      await notify.check()
      expect(fetchDetail).not.toHaveBeenCalled()
      visibility.mockReturnValue('visible')
      let resolve!: (value: Detail) => void
      fetchDetail.mockImplementationOnce(() => new Promise<Detail>(done => { resolve = done }))
      const waiting = notify.check()
      visibility.mockReturnValue('hidden')
      resolve(detail('hidden notice', 'v1', -minute(1), minute(1)))
      await waiting
      expect(notify.open.value).toBe(false)
      expect(seen()).toEqual([])
      visibility.mockReturnValue('visible')
      fetchDetail.mockResolvedValue(detail('hidden notice', 'v1', -minute(1), minute(1)))
      await notify.check()
      expect(notify.open.value).toBe(true)
      expect(seen()).toContain('v1')
    } finally { unmount() }
  })

  it('another account cannot consume my notice; both versions stay independently seen', async () => {
    markContestNoticeSeen('account-1', 'contest-1', 'v1')
    markContestNoticeSeen('account-1', 'contest-1', 'v2')
    const unmount = mount('account-2')
    try {
      fetchDetail.mockResolvedValue(detail('notice', 'v1', -minute(1), minute(1)))
      await notify.check()
      expect(notify.open.value).toBe(true)
      expect(seen('account-2')).toContain('v1')
      expect(seen()).toEqual(expect.arrayContaining(['v1', 'v2']))
    } finally { unmount() }
  })

})
