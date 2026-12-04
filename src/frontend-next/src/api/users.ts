/**
 * 用户中心 API（docs/contracts.md §4）：资料 / 注销 / 会话管理。
 * 数据所有权：所有查询均限定当前登录用户（后端按 user_id 约束）。
 */
import { apiRequest } from './http'
import type {
  PageResult,
  ProblemDetail,
  ProfilePatch,
  User,
  UserRecentSubmission,
  UserSession,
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
