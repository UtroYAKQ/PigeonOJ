import { defineStore } from 'pinia'

import * as authApi from '@/api/auth'
import {
  captureSession, commitSession, isCurrentSession, readInitialToken, requireCurrentSession,
  SessionChangedError,
} from '@/api/session'
import * as usersApi from '@/api/users'
import type { GlobalRoleCode, ProfilePatch, User } from '@/types'
import { useAppStore } from '@/stores/app'

/** 用户 store：登录态 / 当前用户 / 全局角色 / 主题偏好 */
export const useUserStore = defineStore('user', {
  state: () => ({
    token: readInitialToken(),
    user: null as User | null,
    initialized: false,
  }),

  getters: {
    isLoggedIn: (state) => Boolean(state.token),
    /** 当前用户全局角色 code 列表 */
    roles: (state): GlobalRoleCode[] => state.user?.roles ?? [],
    isAdmin: (state) => (state.user?.roles ?? []).includes('admin'),
  },

  actions: {
    /** 应用启动时恢复会话：有 token 则拉取当前用户（路由守卫调用一次） */
    async init(): Promise<void> {
      if (this.initialized) return
      const identity = captureSession(this.token)
      try {
        if (identity.token) {
          const user = await usersApi.getMe()
          requireCurrentSession(identity)
          if (this.token !== identity.token) throw new SessionChangedError()
          this.user = user
          user.theme = useAppStore().setTheme((user.theme ?? 'light') as 'light' | 'dark', user.id, user.updated_at)
        }
        if (isCurrentSession(identity) && this.token === identity.token) {
          if (!identity.token) useAppStore().restoreAnonymousTheme()
          this.initialized = true
        }
      } catch {
        if (isCurrentSession(identity) && this.token === identity.token) {
          await commitSession(identity, '', () => {
            this.token = ''
            this.user = null
            useAppStore().restoreAnonymousTheme()
            this.initialized = true
          })
        }
      }
    },

    async login(email: string, password: string): Promise<void> {
      const identity = captureSession(this.token)
      const res = await authApi.login(email, password)
      const accepted = await commitSession(identity, res.token, () => {
        this.token = res.token
        this.user = res.user
        res.user.theme = useAppStore().setTheme((res.user.theme ?? 'light') as 'light' | 'dark', res.user.id, res.user.updated_at)
        this.initialized = true
      })
      if (!accepted) throw new SessionChangedError()
    },

    async logout(): Promise<void> {
      const identity = captureSession(this.token)
      try {
        await authApi.logout()
      } catch {
        // 登出接口失败不阻断当前会话的本地清理。
      }
      const accepted = await commitSession(identity, '', () => {
        this.token = ''
        this.user = null
        useAppStore().restoreAnonymousTheme()
        this.initialized = true
      })
      if (!accepted) throw new SessionChangedError()
    },

    /** 更新资料（昵称 / 签名 / 头像 / 主题） */
    async updateProfile(patch: ProfilePatch): Promise<User> {
      const identity = captureSession(this.token)
      const userId = this.user?.id
      const updated = await usersApi.updateMe(patch, identity.token)
      if (!isCurrentSession(identity) || this.token !== identity.token || this.user?.id !== userId) {
        throw new SessionChangedError()
      }
      this.user = updated
      if (patch.theme) updated.theme = useAppStore().setTheme((updated.theme ?? patch.theme) as 'light' | 'dark', updated.id, updated.updated_at)
      return updated
    },

    /** 注销账号（软注销，需密码确认） */
    async deactivate(password: string): Promise<void> {
      const identity = captureSession(this.token)
      await usersApi.deleteMe(password)
      const accepted = await commitSession(identity, '', () => {
        this.token = ''
        this.user = null
        useAppStore().restoreAnonymousTheme()
        this.initialized = true
      })
      if (!accepted) throw new SessionChangedError()
    },

    hasRole(code: GlobalRoleCode): boolean {
      return this.roles.includes(code)
    },

    hasAnyRole(codes: string[]): boolean {
      return codes.some((c) => this.roles.includes(c as GlobalRoleCode))
    },
  },
})
