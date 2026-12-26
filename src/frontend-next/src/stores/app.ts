import { defineStore } from 'pinia'
import { fetchSiteConfig } from '@/api/site'
import { applyTheme } from '@/utils/theme'
import { applyFavicon } from '@/utils/favicon'
import type { SiteConfig } from '@/types'

const COLLAPSE_STORAGE_KEY = 'pigeonoj.sider.collapsed'
const THEME_STORAGE_KEY = 'pigeonoj.theme'
export const THEME_SYNC_STORAGE_KEY = 'pigeonoj.theme.sync'
const ANONYMOUS_THEME_KEY = 'pigeonoj.theme.anonymous'

export type ThemeMode = 'light' | 'dark'
type ThemePreference = { owner: string | null; mode: ThemeMode; updatedAt?: string }

function validTheme(mode: unknown): mode is ThemeMode {
  return mode === 'light' || mode === 'dark'
}

// Keep PostgreSQL's sub-millisecond precision in addition to Date.parse's milliseconds.
function themeVersion(value?: string): [number, string] | undefined {
  if (typeof value !== 'string') return
  const ms = Date.parse(value)
  if (!Number.isFinite(ms)) return
  const fraction = /\.(\d+)(?:Z|[+-]\d{2}:\d{2})$/i.exec(value)?.[1] ?? ''
  return [ms, fraction.padEnd(9, '0').slice(3, 9)]
}

function compareThemeVersions(a?: string, b?: string): number {
  const av = themeVersion(a)
  const bv = themeVersion(b)
  if (!av || !bv) return Number(Boolean(av)) - Number(Boolean(bv))
  return av[0] - bv[0] || (av[1] > bv[1] ? 1 : av[1] < bv[1] ? -1 : 0)
}

/** Re-read storage instead of trusting an already queued, stale event. */
export function readSharedTheme(): ThemePreference | null {
  try {
    const raw = localStorage.getItem(THEME_SYNC_STORAGE_KEY)
    const value = raw ? JSON.parse(raw) : null
    if (
      value &&
      (value.owner === null || typeof value.owner === 'string') &&
      validTheme(value.mode)
    ) {
      return value
    }
  } catch {
    /* ignored */
  }
  return null
}

function readAnonymousTheme(): ThemeMode | null {
  try {
    const mode = localStorage.getItem(ANONYMOUS_THEME_KEY)
    if (validTheme(mode)) return mode
    // Before owner-scoped preferences existed the legacy key was used for both.
    const legacy = readSharedTheme() === null ? readStoredTheme() : null
    return validTheme(legacy) ? legacy : null
  } catch {
    return null
  }
}

/** 站点配置兜底值：后端不可达或字段缺失时保证首屏可用。 */
const DEFAULT_SITE_CONFIG: SiteConfig = {
  name: 'PigeonOJ',
  logo: '',
  icp: '',
  default_theme: 'light',
  register_enabled: true,
  email_verify_enabled: true,
  banners: [],
  announcement: '',
}

function readBool(key: string): boolean {
  try {
    return localStorage.getItem(key) === '1'
  } catch {
    return false
  }
}

function readStoredTheme(): string | null {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY)
  } catch {
    return null
  }
}

function initialTheme(): ThemeMode {
  try {
    if (localStorage.getItem('pigeonoj.token')) {
      return readStoredTheme() === 'dark' ? 'dark' : 'light'
    }
  } catch {
    /* ignored */
  }
  return readAnonymousTheme() ?? 'light'
}

/**
 * 应用壳 store：侧栏折叠态、主题模式与公开站点配置。
 * 折叠态与显式选择的主题持久化到 localStorage；主题同时驱动 html.dark（Tailwind / CodeMirror / CSS 变量）。
 * 站点配置来自 GET /site-config：未显式选择主题时应用站点默认主题，名称/Logo/ICP/注册开关驱动壳层展示。
 */
export const useAppStore = defineStore('app', {
  state: () => ({
    collapsed: readBool(COLLAPSE_STORAGE_KEY),
    themeMode: initialTheme(),
    themeOwner: undefined as string | null | undefined,
    themeUpdatedAt: undefined as string | undefined,
    confirmedTheme: initialTheme(),
    siteConfig: { ...DEFAULT_SITE_CONFIG },
  }),

  getters: {
    isDark: (state) => state.themeMode === 'dark',
    /** 站点名（含兜底回退）：页面展示与 tab 标题统一从此取值，禁止各处自行兜底 */
    siteName: (state) => state.siteConfig.name || 'PigeonOJ',
  },

  actions: {
    async loadSiteConfig() {
      try {
        const cfg = await fetchSiteConfig()
        this.siteConfig = { ...DEFAULT_SITE_CONFIG, ...cfg }
        applyFavicon(this.siteConfig.logo)
        // 站点配置就绪后刷新 tab 标题：首次路由守卫执行早于本请求，标题此前用兜底值
        window.dispatchEvent(new Event('pigeonoj:site-config-change'))
        // 用户从未显式选过主题时，跟随站点默认主题；只应用不落盘，便于管理员后续切换默认值
        if (
          (this.themeOwner === null
            ? readAnonymousTheme() === null
            : this.themeOwner === undefined && readStoredTheme() === null) &&
          (cfg.default_theme === 'light' || cfg.default_theme === 'dark')
        ) {
          this.setThemeWithoutPersist(cfg.default_theme)
        }
      } catch {
        /* 拉取失败保持默认值 */
      }
    },
    toggleCollapsed() {
      this.collapsed = !this.collapsed
      try {
        localStorage.setItem(COLLAPSE_STORAGE_KEY, this.collapsed ? '1' : '0')
      } catch {
        /* 忽略 */
      }
    },
    setCollapsed(value: boolean) {
      if (this.collapsed === value) return
      this.toggleCollapsed()
    },
    setTheme(mode: ThemeMode, owner: string | null = null, updatedAt?: string): ThemeMode {
      const shared = readSharedTheme()
      // Delayed profile responses must not replace a newer, confirmed account theme.
      // Legacy unversioned records are accepted only until a server version is known.
      if (owner !== null) {
        if (shared?.owner === owner && compareThemeVersions(shared.updatedAt, updatedAt) > 0) {
          return this.applySharedTheme(shared.mode, owner, shared.updatedAt)
        }
        if (this.themeOwner === owner && compareThemeVersions(this.themeUpdatedAt, updatedAt) > 0) {
          return this.confirmedTheme
        }
      }
      this.applySharedTheme(mode, owner, updatedAt)
      try {
        localStorage.setItem(THEME_STORAGE_KEY, mode)
        if (owner === null) localStorage.setItem(ANONYMOUS_THEME_KEY, mode)
        localStorage.setItem(
          THEME_SYNC_STORAGE_KEY,
          JSON.stringify({
            owner,
            mode,
            ...(owner !== null && themeVersion(updatedAt) ? { updatedAt } : {}),
          }),
        )
      } catch {
        /* 忽略 */
      }
      return mode
    },
    applySharedTheme(mode: ThemeMode, owner: string | null, updatedAt?: string): ThemeMode {
      if (
        owner !== null &&
        this.themeOwner === owner &&
        compareThemeVersions(this.themeUpdatedAt, updatedAt) > 0
      ) {
        return this.confirmedTheme
      }
      this.themeOwner = owner
      this.themeUpdatedAt = owner !== null && themeVersion(updatedAt) ? updatedAt : undefined
      this.confirmedTheme = mode
      this.setThemeWithoutPersist(mode)
      return mode
    },
    restoreAnonymousTheme() {
      this.applySharedTheme(readAnonymousTheme() ?? this.siteConfig.default_theme, null)
    },
    setThemeWithoutPersist(mode: ThemeMode) {
      this.themeMode = mode
      applyTheme(mode)
    },
    toggleTheme() {
      this.setTheme(this.isDark ? 'light' : 'dark')
    },
  },
})
