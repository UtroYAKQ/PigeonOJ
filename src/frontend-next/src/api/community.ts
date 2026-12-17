/**
 * 社区模块 API（docs/contracts.md §11）：官方题解 / 题解分享 / 评论 / 举报 / 广场。
 */
import { apiRequest } from './http'
import { buildQuery } from '@/utils/query'
import type {
  AdminPlazaPost,
  AdminPlazaPostDetail,
  AdminSolution,
  AdminSolutionDetail,
  PlazaPostDetail,

  PlazaPostPayload,
  PlazaPostStatus,
  PlazaPostSummary,
  CommentAdminContext,
  CommentNode,
  CommentPayload,
  CommentTargetType,
  EditorialView,
  PageResult,
  ReportPayload,
  SolutionDetail,
  SolutionPayload,
  SolutionStatus,
  SolutionSummary,
} from '@/types'

/** 官方题解（比赛进行中 3002；草稿题仅管理者可读） */
export function getEditorial(problemId: string, contestId?: string): Promise<EditorialView> {
  return apiRequest(
    'GET',
    `/problems/${problemId}/editorial${buildQuery({ contest_id: contestId })}`,
  )
}

export function listSolutions(
  problemId: string,
  query: {
    page?: number
    page_size?: number
    keyword?: string
    mine?: boolean
    contest_id?: string
  } = {},
): Promise<PageResult<SolutionSummary>> {
  return apiRequest('GET', `/problems/${problemId}/solutions${buildQuery(query)}`)
}

export function createSolution(
  problemId: string,
  payload: SolutionPayload,
): Promise<SolutionDetail> {
  return apiRequest('POST', `/problems/${problemId}/solutions`, payload)
}

export function getSolution(id: string, contestId?: string): Promise<SolutionDetail> {
  return apiRequest('GET', `/solutions/${id}${buildQuery({ contest_id: contestId })}`)
}

export function updateSolution(
  id: string,
  payload: Partial<SolutionPayload>,
): Promise<SolutionDetail> {
  return apiRequest('PUT', `/solutions/${id}`, payload)
}

/** 下架自己的题解（软删；owner / admin） */
export function deleteSolution(id: string): Promise<void> {
  return apiRequest('DELETE', `/solutions/${id}`)
}

/** 评论分页：一级评论（含回复预览）或 parent_id 指定回复页 */
export function listComments(query: {
  target_type: CommentTargetType
  target_id: string
  page?: number
  page_size?: number
  parent_id?: string
  include_deleted?: boolean
  focus_comment_id?: string
}): Promise<PageResult<CommentNode>> {
  return apiRequest('GET', `/comments${buildQuery(query)}`)
}

export function createComment(payload: CommentPayload): Promise<CommentNode> {
  return apiRequest('POST', '/comments', payload)
}

export function deleteComment(id: string): Promise<void> {
  return apiRequest('DELETE', `/comments/${id}`)
}

export function createReport(payload: ReportPayload): Promise<void> {
  return apiRequest('POST', '/reports', payload)
}

// ---- 广场----

export function listPlazaPosts(
  query: {
    page?: number
    page_size?: number
    keyword?: string
    mine?: boolean
  } = {},
): Promise<PageResult<PlazaPostSummary>> {
  return apiRequest('GET', `/plaza${buildQuery(query)}`)
}

export function createPlazaPost(payload: PlazaPostPayload): Promise<PlazaPostDetail> {
  return apiRequest('POST', '/plaza', payload)
}

export function getPlazaPost(id: string): Promise<PlazaPostDetail> {
  return apiRequest('GET', `/plaza/${id}`)
}

export function updatePlazaPost(
  id: string,
  payload: Partial<PlazaPostPayload>,
): Promise<PlazaPostDetail> {
  return apiRequest('PUT', `/plaza/${id}`, payload)
}

export function deletePlazaPost(id: string): Promise<void> {
  return apiRequest('DELETE', `/plaza/${id}`)
}

// ---- 管理端 ----

export function adminListSolutions(
  query: {
    page?: number
    page_size?: number
    status?: SolutionStatus
    keyword?: string
    problem_id?: string
  } = {},
): Promise<PageResult<AdminSolution>> {
  return apiRequest('GET', `/admin/solutions${buildQuery(query)}`)
}

export function adminGetSolution(id: string): Promise<AdminSolutionDetail> {
  return apiRequest('GET', `/admin/solutions/${id}`)
}

export function adminSetSolutionStatus(
  id: string,
  status: 'published' | 'removed',
): Promise<void> {
  return apiRequest('PUT', `/admin/solutions/${id}/status`, { status })
}

export function adminSetCommentStatus(id: string, isDeleted: boolean): Promise<void> {
  return apiRequest('PUT', `/admin/comments/${id}/status`, { is_deleted: isDeleted })
}

export function adminGetComment(id: string): Promise<CommentAdminContext> {
  return apiRequest('GET', `/admin/comments/${id}`)
}

export function adminListPlazaPosts(
  query: {
    page?: number
    page_size?: number
    status?: PlazaPostStatus
    keyword?: string
  } = {},
): Promise<PageResult<AdminPlazaPost>> {
  return apiRequest('GET', `/admin/plaza${buildQuery(query)}`)
}

export function adminGetPlazaPost(id: string): Promise<AdminPlazaPostDetail> {
  return apiRequest('GET', `/admin/plaza/${id}`)
}

export function adminSetPlazaPostStatus(
  id: string,
  status: 'published' | 'removed',
): Promise<void> {
  return apiRequest('PUT', `/admin/plaza/${id}/status`, { status })
}