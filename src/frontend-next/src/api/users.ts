/**
 * 用户中心 API（docs/contracts.md §4）：资料 / 注销 / 会话管理。
 * 数据所有权：所有查询均限定当前登录用户（后端按 user_id 约束）。
 */
import { apiRequest } from './http'
import type {
  FollowState,
  PageResult,
  ProblemDetail,
  ProfilePatch,
  User,
  UserRecentSubmission,
  UserSession,
  UserSocialItem,
  UserSocialQuery,
  UserStats,
  UserSubmissionQuery,
} from '@/types'

/** GET /users/me — 当前用户（auth） */
export function getMe() {
  return apiRequest<User>('GET', '/users/me')
}

/** PUT /users/me — 更新资料（auth） */
export function updateMe(patch: ProfilePatch) {
  return apiRequest<User>('PUT', '/users/me', patch)
}

/** DELETE /users/me — 注销账号（软注销，auth，需密码确认） */
export function deleteMe(password: string) {
  return apiRequest<null>('DELETE', '/users/me', { password })
}

/** GET /users/me/stats — 个人做题统计（汇总 + 近一年每日活跃） */
export function getMyStats() {
  return apiRequest<UserStats>('GET', '/users/me/stats')
}

/** GET /users/me/problems/{id} — 个人中心题目豁免入口（本人提交/收藏过的题目） */
export function getUserEnteredProblem(problemId: string): Promise<ProblemDetail> {
  return apiRequest('GET', `/users/me/problems/${problemId}`)
}

/** GET /users/me/submissions — 本人最近提交（分页，排除验题） */
export function getMySubmissions(
  query: UserSubmissionQuery = {},
): Promise<PageResult<UserRecentSubmission>> {
  const params = new URLSearchParams()
  if (query.page) params.set('page', String(query.page))
  if (query.page_size) params.set('page_size', String(query.page_size))
  const qs = params.toString()
  return apiRequest('GET', `/users/me/submissions${qs ? `?${qs}` : ''}`)
}

/** GET /users/me/sessions — 会话列表（auth） */
export function listSessions() {
  return apiRequest<UserSession[]>('GET', '/users/me/sessions')
}

/** DELETE /users/me/sessions/:sid — 注销指定会话（owner） */
export function revokeSession(sessionId: string) {
  return apiRequest<null>('DELETE', `/users/me/sessions/${sessionId}`)
}

/** DELETE /users/me/sessions — 下线其他设备（批量撤销除当前会话外的全部有效会话） */
export function revokeOtherSessions() {
  return apiRequest<null>('DELETE', '/users/me/sessions')
}

// ---- 社交（docs/contracts.md §4.2.1） ----

function socialQueryString(query: UserSocialQuery): string {
  const params = new URLSearchParams()
  if (query.page) params.set('page', String(query.page))
  if (query.page_size) params.set('page_size', String(query.page_size))
  if (query.keyword) params.set('keyword', query.keyword)
  const qs = params.toString()
  return qs ? `?${qs}` : ''
}

/** GET /users/search — 按昵称模糊搜索用户（仅登录） */
export function searchUsers(keyword: string): Promise<UserSocialItem[]> {
  return apiRequest('GET', `/users/search${socialQueryString({ keyword })}`)
}

/** GET /users/{id}/following — 某用户的关注列表 */
export function listUserFollowing(
  userId: string,
  query: UserSocialQuery = {},
): Promise<PageResult<UserSocialItem>> {
  return apiRequest('GET', `/users/${userId}/following${socialQueryString(query)}`)
}

/** GET /users/{id}/followers — 某用户的粉丝列表 */
export function listUserFollowers(
  userId: string,
  query: UserSocialQuery = {},
): Promise<PageResult<UserSocialItem>> {
  return apiRequest('GET', `/users/${userId}/followers${socialQueryString(query)}`)
}

/** POST /users/{id}/follow — 关注用户（幂等） */
export function followUser(userId: string): Promise<FollowState> {
  return apiRequest('POST', `/users/${userId}/follow`)
}

/** DELETE /users/{id}/follow — 取消关注（幂等） */
export function unfollowUser(userId: string): Promise<FollowState> {
  return apiRequest('DELETE', `/users/${userId}/follow`)
}
