import { describe, expect, it } from 'vitest'

import { avatarImageUrl, siteImageSrcset, siteImageUrl } from './image'

const SITE_URL = '/api/v1/files/users/abc/avatar/def'

describe('siteImageUrl', () => {
  it('站内文件按目标宽度就近向上取档', () => {
    expect(siteImageUrl(SITE_URL, 36)).toBe(`${SITE_URL}?w=96`)
    expect(siteImageUrl(SITE_URL, 96)).toBe(`${SITE_URL}?w=96`)
    expect(siteImageUrl(SITE_URL, 500)).toBe(`${SITE_URL}?w=640`)
    expect(siteImageUrl(SITE_URL, 1000)).toBe(`${SITE_URL}?w=1280`)
    expect(siteImageUrl(SITE_URL, 4000)).toBe(`${SITE_URL}?w=1280`)
  })

  it('外链、已带 query 与空值不改写', () => {
    expect(siteImageUrl('https://cdn.example.com/a.png', 96)).toBe('https://cdn.example.com/a.png')
    expect(siteImageUrl(`${SITE_URL}?w=192`, 96)).toBe(`${SITE_URL}?w=192`)
    expect(siteImageUrl(`${SITE_URL}#frame`, 96)).toBe(`${SITE_URL}#frame`)
    expect(siteImageUrl(null, 96)).toBe('')
    expect(siteImageUrl('', 96)).toBe('')
  })
})

describe('siteImageSrcset', () => {
  it('only emits existing backend width tiers for unsigned site-managed images', () => {
    expect(siteImageSrcset(SITE_URL)).toBe([384, 640, 960, 1280].map(width => `${SITE_URL}?w=${width} ${width}w`).join(', '))
    expect(siteImageSrcset('https://cdn.example.com/banner.png')).toBeUndefined()
    expect(siteImageSrcset(`${SITE_URL}?w=192`)).toBeUndefined()
    expect(siteImageSrcset(`${SITE_URL}#frame`)).toBeUndefined()
    expect(siteImageSrcset(null)).toBeUndefined()
  })
})

describe('avatarImageUrl', () => {
  it('常见头像尺寸统一取 192 档', () => {
    for (const size of [18, 20, 28, 36, 40, 56, 64, 72]) {
      expect(avatarImageUrl(SITE_URL, size)).toBe(`${SITE_URL}?w=192`)
    }
  })

  it('较大展示尺寸按 2x 向上取档', () => {
    expect(avatarImageUrl(SITE_URL, 120)).toBe(`${SITE_URL}?w=384`)
  })
})
