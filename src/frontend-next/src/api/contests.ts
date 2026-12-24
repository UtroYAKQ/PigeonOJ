import { apiRequest } from './http'
import { buildQuery } from '@/utils/query'
import type {
  Board,
  ContestCreatePayload,
  ContestDetail,
  ContestEditPayload,
  ContestListQuery,
  ContestProblemItem,
  ContestSubmissionItem,
  ContestSummary,
  MyContestItem,
  PageResult,
  ScoreboardShow,
  Submission,
} from '@/types'

/** 比赛中心：公开比赛（可按状态过滤） */
export function listContests(query: ContestListQuery = {}): Promise<PageResult<ContestSummary>> {
  return apiRequest('GET', `/contests${buildQuery(query)}`)
}

/** 我的比赛（我报名的比赛 + 报名状态） */
export function listMyContests(query: ContestListQuery = {}): Promise<PageResult<MyContestItem>> {
  return apiRequest('GET', `/contests/me${buildQuery(query)}`)
}

export function getContest(id: string): Promise<ContestDetail> {
  return apiRequest('GET', `/contests/${id}`)
}

/** 创建比赛（admin/tutor） */
export function createContest(body: ContestCreatePayload): Promise<ContestSummary> {
  return apiRequest('POST', '/contests', body)
}

/** 编辑比赛（缺省不动；problems 传即全量重排） */
export function updateContest(id: string, body: ContestEditPayload): Promise<ContestSummary> {
  return apiRequest('PUT', `/contests/${id}`, body)
}

/** 创建或轮换比赛邀请链接；令牌只在本次操作返回。 */
export function createContestInviteLink(id: string): Promise<{ token: string }> {
  return apiRequest('PUT', `/contests/${id}/invite-link`)
}

export function revokeContestInviteLink(id: string): Promise<null> {
  return apiRequest('DELETE', `/contests/${id}/invite-link`)
}

export function redeemContestInviteLink(
  id: string,
  token: string,
): Promise<{ contest_type: 'public' | 'team'; team_id: string | null }> {
  return apiRequest('POST', `/contests/${id}/invite-link/redeem`, { token })
}

/** 报名（重复 3003，截止 3002） */
export function updateParticipantIdentifier(id: string, value: string): Promise<null> {
  return apiRequest('PUT', `/contests/${id}/registration/identifier`, { participant_identifier: value })
}

export function registerContest(id: string, value?: string): Promise<null> {
  return apiRequest('POST', `/contests/${id}/register`, value == null ? undefined : { participant_identifier: value })
}

/** 比赛题目列表（已报名 + 开赛后） */
export function listContestProblems(id: string): Promise<ContestProblemItem[]> {
  return apiRequest('GET', `/contests/${id}/problems`)
}

/** 编排页题目搜索（统一入口）：公开题 + 本人私有题（已发布），仅比赛管理角色 */
export function searchContestProblems(
  contestId: string,
  query: { keyword?: string; page?: number; page_size?: number } = {},
): Promise<PageResult<ContestProblemItem>> {
  return apiRequest('GET', `/contests/${contestId}/problems/search${buildQuery(query)}`)
}

/** 比赛内题目详情（统一入口）：与题库详情装配一致 */
export function getContestProblem(
  contestId: string,
  problemId: string,
): Promise<import('@/types').ProblemDetail> {
  return apiRequest('GET', `/contests/${contestId}/problems/${problemId}`)
}

export function runContestProblemCode(
  contestId: string,
  problemId: string,
  body: Pick<import('@/types').SelfTestPayload, 'language' | 'code' | 'input'>,
): Promise<import('@/types').SelfTestResult> {
  return apiRequest('POST', `/contests/${contestId}/problems/${problemId}/run-code`, body)
}

/** 比赛交题（统一入口）：窗口校验后落 contest 提交；赛后自动补题标记 */
export function createContestSubmission(
  contestId: string,
  problemId: string,
  body: { language: string; code: string },
  testOnly = false,
): Promise<{ submission_id: string; status: string }> {
  return apiRequest('POST', `/contests/${contestId}/problems/${problemId}/submissions${testOnly ? '?test_only=true' : ''}`, body)
}

/** 榜单（封榜时按冻结快照展示）；reveal=管理角色查看真实榜（含封榜期成绩） */
export function getContestBoard(id: string, reveal = false): Promise<Board> {
  return apiRequest('GET', `/contests/${id}/board${reveal ? '?reveal=true' : ''}`)
}

/** 比赛提交记录（管理角色随时可见，参赛者赛后开放）；
 * keyword 模糊匹配提交人昵称，language / status / problem_id 精确过滤 */
export function listContestSubmissions(
  id: string,
  query: {
    page?: number
    page_size?: number
    keyword?: string
    language?: string
    status?: string
    problem_id?: string
  } = {},
): Promise<PageResult<ContestSubmissionItem>> {
  return apiRequest('GET', `/contests/${id}/submissions${buildQuery(query)}`)
}

/** 比赛提交详情（统一入口：窗口校验后复用判题详情装配） */
export function getContestSubmission(contestId: string, submissionId: string): Promise<Submission> {
  return apiRequest('GET', `/contests/${contestId}/submissions/${submissionId}`)
}

/** 榜单单格成功提交（赛后开放）：该 (选手, 题目) 比赛内的 AC 提交列表 */
export function listContestCellAccepted(
  contestId: string,
  userId: string,
  problemId: string,
): Promise<ContestSubmissionItem[]> {
  return apiRequest('GET', `/contests/${contestId}/board/${userId}/${problemId}/accepted`)
}

/** 手动解冻榜单（admin/tutor）：从 submissions 重算并回填封榜期结果（仅赛后） */
export function unfreezeContestBoard(id: string): Promise<ContestSummary> {
  return apiRequest('POST', `/contests/${id}/unfreeze`)
}

/** 更新比赛公告（管理角色，赛时可改；空字符串 = 清空） */
export function updateContestAnnouncement(
  id: string,
  announcement: string,
): Promise<ContestSummary> {
  return apiRequest('PUT', `/contests/${id}/announcement`, { announcement })
}

/** 赛前延迟开赛：开始 / 结束 / 封榜整体后移，比赛时长不变 */
export function delayContestStart(id: string, minutes: number): Promise<ContestSummary> {
  return apiRequest('POST', `/contests/${id}/delay-start`, { minutes })
}

/** 赛时延时：仅进行中可用；已结束不可延时，新结束时间必须晚于当前结束时间 */
export function extendContest(id: string, endTime: string): Promise<ContestSummary> {
  return apiRequest('POST', `/contests/${id}/extend`, { end_time: endTime })
}

/** 调整封榜时间（未封榜时可改；null = 取消封榜） */
export function updateContestFreezeTime(
  id: string,
  freezeTime: string | null,
): Promise<ContestSummary> {
  return apiRequest('PUT', `/contests/${id}/freeze-time`, { freeze_time: freezeTime })
}

/** 滚榜数据（管理角色专用，只读不解冻）：快照榜 + 最终榜 + 封榜期揭晓序列 */
export function getScoreboardShow(id: string): Promise<ScoreboardShow> {
  return apiRequest('GET', `/contests/${id}/scoreboard-show`)
}
