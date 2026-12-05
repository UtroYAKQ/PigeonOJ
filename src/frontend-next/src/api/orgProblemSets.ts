import { apiRequest } from './http'
import { buildQuery } from '@/utils/query'
import type {
  OrgProblemSetCreatePayload,
  OrgProblemSetListQuery,
  PageResult,
  ProblemSetDetail,
  ProblemSetEditPayload,
  ProblemSetItemsPayload,
  ProblemSetSummary,
  TeamProblemSummary,
} from '@/types'

/** 组织预设题单列表（组织成员可见；默认仅未下线） */
export function listOrgProblemSets(
  orgId: string,
  query: OrgProblemSetListQuery = {},
): Promise<PageResult<ProblemSetSummary>> {
  return apiRequest('GET', `/orgs/${orgId}/problem-sets${buildQuery(query)}`)
}

/** 组织题单详情（组织成员门 + 归属校验） */
export function getOrgProblemSet(orgId: string, setId: string): Promise<ProblemSetDetail> {
  return apiRequest('GET', `/orgs/${orgId}/problem-sets/${setId}`)
}

/** 创建组织预设题单（org_admin；可见性恒 org_visible） */
export function createOrgProblemSet(
  orgId: string,
  body: OrgProblemSetCreatePayload,
): Promise<ProblemSetSummary> {
  return apiRequest('POST', `/orgs/${orgId}/problem-sets`, body)
}

/** 编辑组织题单元信息（org_admin；缺省不动） */
export function updateOrgProblemSet(
  orgId: string,
  setId: string,
  body: ProblemSetEditPayload,
): Promise<ProblemSetSummary> {
  return apiRequest('PUT', `/orgs/${orgId}/problem-sets/${setId}`, body)
}

/** 编排组织题单题目（全量替换；候选=本组织题 ∪ 全站公开题） */
export function replaceOrgProblemSetItems(
  orgId: string,
  setId: string,
  body: ProblemSetItemsPayload,
): Promise<null> {
  return apiRequest('PUT', `/orgs/${orgId}/problem-sets/${setId}/items`, body)
}

/** 下线组织题单（软归档，不物理删除） */
export function archiveOrgProblemSet(orgId: string, setId: string): Promise<ProblemSetSummary> {
  return apiRequest('POST', `/orgs/${orgId}/problem-sets/${setId}/archive`)
}

/** 组织题单编排候选（org_admin）：已发布 +（本组织题 ∪ 全站公开题） */
export function searchOrgArrangeableProblems(
  orgId: string,
  query: { keyword?: string; page?: number; page_size?: number } = {},
): Promise<PageResult<TeamProblemSummary>> {
  return apiRequest(
    'GET',
    `/orgs/${orgId}/problem-sets/arrangeable-problems${buildQuery(query)}`,
  )
}