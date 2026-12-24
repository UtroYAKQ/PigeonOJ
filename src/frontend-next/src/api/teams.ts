/**
 * 团队模块 API（docs/contracts.md §6）。
 * 团队角色经后端 user_roles（scope='team'）判定；前端按 TeamDetail.my_role 控制交互显隐。
 */
import type { AdminContestRegistration } from './admin'
import { apiRequest } from './http'
import { buildQuery } from '@/utils/query'
import type {
  Board,
  ContestCreatePayload,
  ContestDetail,
  ContestEditPayload,
  ContestProblemItem,
  ContestSubmissionItem,
  ContestSummary,
  PageResult,
  ProblemDetail,
  ScoreboardShow,
  Submission,
  ProblemSetDetail,
  ProblemSetItemAddPayload,
  ProblemSetItemMovePayload,
  ProblemSetItemsArrangePayload,
  ProblemSetItemsPayload,
  ProblemSetSummary,
  TeamApplicationItem,
  TeamDetail,
  TeamInviteCreated,
  TeamInviteResolved,
  TeamListQuery,
  TeamMemberItem,
  TeamProblemListQuery,
  TeamProblemReferenceBatchPayload,
  TeamProblemReferenceBatchResult,
  TeamProblemReferencePayload,
  TeamProblemSetImportPayload,
  TeamProblemSummary,
  TeamSetCreatePayload,
  TeamSetListQuery,
  TeamSetBoard,
  TeamSetSubmissionItem,
  TeamSetSubmissionQuery,
  TeamSummary,
  TeamContestListQuery,
  TeamUpsertPayload,
} from '@/types'

/** 团队中心列表：默认仅公开在册团队；mine=true 为「我的团队」勾选（须登录） */
export function listTeams(query: TeamListQuery = {}): Promise<PageResult<TeamSummary>> {
  return apiRequest('GET', `/teams${buildQuery(query)}`)
}

/** 我的团队列表（在册成员；带成员数与我的角色；keyword 模糊匹配团队名称） */
export function listMyTeams(
  query: { page?: number; page_size?: number; keyword?: string } = {},
): Promise<{ items: TeamSummary[]; total: number; page: number; page_size: number }> {
  return apiRequest('GET', `/teams/mine${buildQuery(query)}`)
}

/** 团队详情（成员可见） */
export function getTeam(id: string): Promise<TeamDetail> {
  return apiRequest('GET', `/teams/${id}`)
}

/** 编辑团队信息（team_creator / team_admin；缺省不动） */
export function updateTeam(id: string, body: Partial<TeamUpsertPayload>): Promise<TeamDetail> {
  return apiRequest('PUT', `/teams/${id}`, body)
}

/** 成员列表（团队任意角色可查；keyword 模糊昵称） */
export function listTeamMembers(
  id: string,
  query: { page?: number; page_size?: number; keyword?: string; status?: string } = {},
): Promise<{ items: TeamMemberItem[]; total: number; page: number; page_size: number }> {
  return apiRequest('GET', `/teams/${id}/members${buildQuery(query)}`)
}

/** 生成邀请链接（team_creator / team_admin；写 Redis，TTL 取配置） */
export function createTeamInvite(id: string): Promise<TeamInviteCreated> {
  return apiRequest('POST', `/teams/${id}/invites`)
}

/** 解析邀请链接（public） */
export function resolveTeamInvite(token: string): Promise<TeamInviteResolved> {
  return apiRequest('GET', `/teams/invites/${token}`)
}

/** 提交加入申请（invite_token 可选） */
export function submitTeamApplication(id: string, inviteToken?: string): Promise<null> {
  return apiRequest('POST', `/teams/${id}/applications`, {
    invite_token: inviteToken || undefined,
  })
}

/** 申请列表（team_creator / team_admin；status 缺省 = pending） */
export function listTeamApplications(
  id: string,
  query: { page?: number; page_size?: number; status?: string } = {},
): Promise<{ items: TeamApplicationItem[]; total: number; page: number; page_size: number }> {
  return apiRequest('GET', `/teams/${id}/applications${buildQuery(query)}`)
}

/** 审批加入申请（通过写在册成员 + team_member 授权） */
export function reviewTeamApplication(
  id: string,
  applicationId: string,
  approve: boolean,
): Promise<null> {
  return apiRequest('POST', `/teams/${id}/applications/${applicationId}/review`, { approve })
}

/** 分配 / 取消团队管理员（仅创建者） */
export function setTeamAdmin(id: string, userId: string, isAdmin: boolean): Promise<null> {
  return apiRequest('PUT', `/teams/${id}/members/${userId}/admin`, { is_admin: isAdmin })
}

/** 踢出成员（team_creator / team_admin） */
export function kickTeamMember(id: string, userId: string): Promise<null> {
  return apiRequest('DELETE', `/teams/${id}/members/${userId}`)
}

/** 设置成员备注（本人可备注自己；团队创建者 / 管理员可备注任意成员；null = 清除） */
export function setTeamMemberNote(id: string, userId: string, note: string | null): Promise<null> {
  return apiRequest('PUT', `/teams/${id}/members/${userId}/note`, { note })
}

/** 主动退出（成员本人；创建者不可退出） */
export function exitTeam(id: string): Promise<null> {
  return apiRequest('POST', `/teams/${id}/exit`)
}

/** 解散团队（软解散，仅创建者） */
export function disbandTeam(id: string): Promise<null> {
  return apiRequest('DELETE', `/teams/${id}`)
}

/* ==================== 团队空间（题库 / 题单 / 比赛，docs/contracts.md §6.4） ==================== */

/** 团队题库列表：成员 / 管理同见该团队已引用的已发布真实题（团队侧只读） */
export function listTeamProblems(
  teamId: string,
  query: TeamProblemListQuery = {},
): Promise<PageResult<TeamProblemSummary>> {
  return apiRequest('GET', `/teams/${teamId}/problems${buildQuery(query)}`)
}

/** 引用本人全站题目进入团队题库（team_creator / team_admin；单向，无移出通道） */
export function referenceTeamProblem(
  teamId: string,
  body: TeamProblemReferencePayload,
): Promise<TeamProblemSummary> {
  return apiRequest('POST', `/teams/${teamId}/problems/references`, body)
}

/** 批量引用（一次 1~50 题，部分成功逐题返回失败项） */
export function referenceTeamProblemsBatch(
  teamId: string,
  body: TeamProblemReferenceBatchPayload,
): Promise<TeamProblemReferenceBatchResult> {
  return apiRequest('POST', `/teams/${teamId}/problems/references/batch`, body)
}

/** 团队编排候选搜索（team_creator / team_admin）：本团队题目 ∪ 全站公开 ∪ 本人私有 */
export function searchTeamArrangeableProblems(
  teamId: string,
  query: { keyword?: string; page?: number; page_size?: number } = {},
): Promise<PageResult<TeamProblemSummary>> {
  return apiRequest('GET', `/teams/${teamId}/problems/arrangeable${buildQuery(query)}`)
}

/** 团队题目引用候选搜索（team_creator / team_admin）：本人创建 + 已发布 +
 * 全站题 + 未被该团队引用过（同团队同源仅一份快照） */
export function searchTeamReferenceableProblems(
  teamId: string,
  query: { keyword?: string; page?: number; page_size?: number } = {},
): Promise<PageResult<TeamProblemSummary>> {
  return apiRequest('GET', `/teams/${teamId}/problems/referenceable${buildQuery(query)}`)
}

/** 团队题库内题目详情（统一入口）：团队可见 + 归属校验后与题库详情装配一致 */
export function getTeamProblem(teamId: string, problemId: string): Promise<ProblemDetail> {
  return apiRequest('GET', `/teams/${teamId}/problems/${problemId}`)
}

/** 团队上下文编辑题面（编辑向导第一步）：成员门 + 归属校验后复用题库 update */
export function updateTeamProblemStatement(
  teamId: string,
  problemId: string,
  body: import('@/types').ProblemEditPayload,
): Promise<TeamProblemSummary> {
  return apiRequest('PUT', `/teams/${teamId}/problems/${problemId}/statement`, body)
}

/** 团队题库内交题（统一入口）：团队门控通过后走统一判题链路 */
export function createTeamProblemSubmission(
  teamId: string,
  problemId: string,
  body: { language: string; code: string },
): Promise<{ submission_id: string; status: string }> {
  return apiRequest('POST', `/teams/${teamId}/problems/${problemId}/submissions`, body)
}

/** 团队题库内用户自测（豁免题库可见性；经团队上下文端点派发） */
export function runTeamProblemCode(
  teamId: string,
  problemId: string,
  body: { language: string; code: string; input?: string },
): Promise<import('@/types').SelfTestResult> {
  return apiRequest('POST', `/teams/${teamId}/problems/${problemId}/run-code`, body)
}

/** 团队题单列表（默认仅未下线；团队管理视图可传 status） */
export function listTeamProblemSets(
  teamId: string,
  query: TeamSetListQuery = {},
): Promise<PageResult<ProblemSetSummary>> {
  return apiRequest('GET', `/teams/${teamId}/problem-sets${buildQuery(query)}`)
}

/** 团队题单详情（团队上下文统一入口；不走 /problem-sets/{id}） */
export function getTeamProblemSet(
  teamId: string,
  setId: string,
  query: { page?: number; page_size?: number } = {},
): Promise<ProblemSetDetail> {
  return apiRequest('GET', `/teams/${teamId}/problem-sets/${setId}${buildQuery(query)}`)
}

/** 团队题单排行榜（团队成员可见；成员按总分排行 + 各题最高分，分页） */
export function getTeamProblemSetBoard(
  teamId: string,
  setId: string,
  query: { page?: number; page_size?: number } = {},
): Promise<TeamSetBoard> {
  return apiRequest('GET', `/teams/${teamId}/problem-sets/${setId}/board${buildQuery(query)}`)
}

/** 团队题单提交记录（仅团队管理者可见；分页 + 昵称 / 语言 / 状态 / 题目筛选） */
export function listTeamProblemSetSubmissions(
  teamId: string,
  setId: string,
  query: TeamSetSubmissionQuery = {},
): Promise<PageResult<TeamSetSubmissionItem>> {
  return apiRequest(
    'GET',
    `/teams/${teamId}/problem-sets/${setId}/submissions${buildQuery(query)}`,
  )
}

/** 团队题单提交详情（仅团队管理者可见；含代码与逐测试点结果） */
export function getTeamProblemSetSubmission(
  teamId: string,
  setId: string,
  submissionId: string,
): Promise<Submission> {
  return apiRequest(
    'GET',
    `/teams/${teamId}/problem-sets/${setId}/submissions/${submissionId}`,
  )
}

/** 团队题单内题目详情（团队上下文统一入口） */
export function getTeamSetProblem(
  teamId: string,
  setId: string,
  problemId: string,
): Promise<ProblemDetail> {
  return apiRequest('GET', `/teams/${teamId}/problem-sets/${setId}/problems/${problemId}`)
}

/** 团队题单内交题（团队上下文统一入口） */
export function createTeamSetProblemSubmission(
  teamId: string,
  setId: string,
  problemId: string,
  body: { language: string; code: string },
): Promise<{ submission_id: string; status: string }> {
  return apiRequest(
    'POST',
    `/teams/${teamId}/problem-sets/${setId}/problems/${problemId}/submissions`,
    body,
  )
}

/** 团队题单内用户自测（豁免题库可见性；团队上下文派发） */
export function runTeamSetProblemCode(
  teamId: string,
  setId: string,
  problemId: string,
  body: { language: string; code: string; input?: string },
): Promise<import('@/types').SelfTestResult> {
  return apiRequest(
    'POST',
    `/teams/${teamId}/problem-sets/${setId}/problems/${problemId}/run-code`,
    body,
  )
}

/** 创建团队题单（team_creator / team_admin；团队题单恒 team_visible） */
export function createTeamProblemSet(
  teamId: string,
  body: TeamSetCreatePayload,
): Promise<ProblemSetSummary> {
  return apiRequest('POST', `/teams/${teamId}/problem-sets`, body)
}

/** 编排团队题单（team_creator / team_admin）：候选 = 本团队题目 ∪ 全站公开 ∪ 本人私有 */
export function replaceTeamProblemSetItems(
  teamId: string,
  setId: string,
  body: ProblemSetItemsPayload,
): Promise<null> {
  return apiRequest('PUT', `/teams/${teamId}/problem-sets/${setId}/items`, body)
}

/** 编排团队题单：按页整页批量提交（删除 / 本页重排 / 末尾追加，统一保存） */
export function arrangeTeamProblemSetItems(
  teamId: string,
  setId: string,
  body: ProblemSetItemsArrangePayload,
): Promise<null> {
  return apiRequest('PUT', `/teams/${teamId}/problem-sets/${setId}/items/batch`, body)
}

/** 编排团队题单：向末尾添加单题（增量） */
export function addTeamProblemSetItem(
  teamId: string,
  setId: string,
  body: ProblemSetItemAddPayload,
): Promise<null> {
  return apiRequest('POST', `/teams/${teamId}/problem-sets/${setId}/items`, body)
}

/** 编排团队题单：移除单题（增量） */
export function removeTeamProblemSetItem(
  teamId: string,
  setId: string,
  problemId: string,
): Promise<null> {
  return apiRequest('DELETE', `/teams/${teamId}/problem-sets/${setId}/items/${problemId}`)
}

/** 编排团队题单：移动单题到指定位置（增量，服务端重排） */
export function moveTeamProblemSetItem(
  teamId: string,
  setId: string,
  problemId: string,
  body: ProblemSetItemMovePayload,
): Promise<null> {
  return apiRequest(
    'PUT',
    `/teams/${teamId}/problem-sets/${setId}/items/${problemId}/position`,
    body,
  )
}

/** 下线团队题单（team_creator / team_admin；不做物理删除） */
export function archiveTeamProblemSet(teamId: string, setId: string): Promise<ProblemSetSummary> {
  return apiRequest('POST', `/teams/${teamId}/problem-sets/${setId}/archive`)
}

/** 从组织预设题单一键导入团队题单（团队管理者 + 来源组织管理员；仅同组织） */
export function importOrgProblemSet(
  teamId: string,
  body: TeamProblemSetImportPayload,
): Promise<ProblemSetSummary> {
  return apiRequest('POST', `/teams/${teamId}/problem-sets/import`, body)
}

/** 团队比赛列表（成员可见，全部状态） */
export function listTeamContests(
  teamId: string,
  query: TeamContestListQuery = {},
): Promise<PageResult<ContestSummary>> {
  return apiRequest('GET', `/teams/${teamId}/contests${buildQuery(query)}`)
}

/** 创建团队比赛（team_creator / team_admin；contest_type='team'） */
export function createTeamContest(
  teamId: string,
  body: ContestCreatePayload,
): Promise<ContestSummary> {
  return apiRequest('POST', `/teams/${teamId}/contests`, body)
}

/** 团队比赛详情（团队上下文统一入口） */
export function getTeamContest(teamId: string, contestId: string): Promise<ContestDetail> {
  return apiRequest('GET', `/teams/${teamId}/contests/${contestId}`)
}

export function updateTeamContest(
  teamId: string,
  contestId: string,
  body: ContestEditPayload,
): Promise<ContestSummary> {
  return apiRequest('PUT', `/teams/${teamId}/contests/${contestId}`, body)
}

export function listTeamContestRegistrations(teamId: string, contestId: string, query: { page: number; page_size: number; keyword?: string }) {
  return apiRequest<PageResult<AdminContestRegistration>>('GET', `/teams/${teamId}/contests/${contestId}/registrations${buildQuery(query)}`)
}

export function updateTeamParticipantIdentifier(teamId: string, contestId: string, value: string): Promise<null> {
  return apiRequest('PUT', `/teams/${teamId}/contests/${contestId}/registration/identifier`, { participant_identifier: value })
}

export function registerTeamContest(teamId: string, contestId: string, value?: string): Promise<null> {
  return apiRequest('POST', `/teams/${teamId}/contests/${contestId}/register`, value == null ? undefined : { participant_identifier: value })
}

export function listTeamContestProblems(
  teamId: string,
  contestId: string,
): Promise<ContestProblemItem[]> {
  return apiRequest('GET', `/teams/${teamId}/contests/${contestId}/problems`)
}

/** 团队比赛编排候选搜索（team_creator / team_admin） */
export function searchTeamContestProblems(
  teamId: string,
  contestId: string,
  query: { keyword?: string; page?: number; page_size?: number } = {},
): Promise<PageResult<ContestProblemItem>> {
  return apiRequest(
    'GET',
    `/teams/${teamId}/contests/${contestId}/problems/search${buildQuery(query)}`,
  )
}

export function getTeamContestProblem(
  teamId: string,
  contestId: string,
  problemId: string,
): Promise<ProblemDetail> {
  return apiRequest('GET', `/teams/${teamId}/contests/${contestId}/problems/${problemId}`)
}

export function runTeamContestProblemCode(
  teamId: string,
  contestId: string,
  problemId: string,
  body: Pick<import('@/types').SelfTestPayload, 'language' | 'code' | 'input'>,
): Promise<import('@/types').SelfTestResult> {
  return apiRequest('POST', `/teams/${teamId}/contests/${contestId}/problems/${problemId}/run-code`, body)
}

export function createTeamContestSubmission(
  teamId: string,
  contestId: string,
  problemId: string,
  body: { language: string; code: string },
  testOnly = false,
): Promise<{ submission_id: string; status: string }> {
  return apiRequest(
    'POST',
    `/teams/${teamId}/contests/${contestId}/problems/${problemId}/submissions${testOnly ? '?test_only=true' : ''}`,
    body,
  )
}

/** 团队比赛榜单；reveal=团队管理角色查看真实榜（含封榜期成绩） */
export function getTeamContestBoard(
  teamId: string,
  contestId: string,
  reveal = false,
): Promise<Board> {
  return apiRequest(
    'GET',
    `/teams/${teamId}/contests/${contestId}/board${reveal ? '?reveal=true' : ''}`,
  )
}

export function listTeamContestSubmissions(
  teamId: string,
  contestId: string,
  query: {
    page?: number
    page_size?: number
    keyword?: string
    language?: string
    status?: string
    problem_id?: string
  } = {},
): Promise<PageResult<ContestSubmissionItem>> {
  return apiRequest('GET', `/teams/${teamId}/contests/${contestId}/submissions${buildQuery(query)}`)
}

export function getTeamContestSubmission(
  teamId: string,
  contestId: string,
  submissionId: string,
): Promise<Submission> {
  return apiRequest('GET', `/teams/${teamId}/contests/${contestId}/submissions/${submissionId}`)
}

export function listTeamContestCellAccepted(
  teamId: string,
  contestId: string,
  userId: string,
  problemId: string,
): Promise<ContestSubmissionItem[]> {
  return apiRequest(
    'GET',
    `/teams/${teamId}/contests/${contestId}/board/${userId}/${problemId}/accepted`,
  )
}

export function unfreezeTeamContestBoard(
  teamId: string,
  contestId: string,
): Promise<ContestSummary> {
  return apiRequest('POST', `/teams/${teamId}/contests/${contestId}/unfreeze`)
}

export function updateTeamContestAnnouncement(
  teamId: string,
  contestId: string,
  announcement: string,
): Promise<ContestSummary> {
  return apiRequest('PUT', `/teams/${teamId}/contests/${contestId}/announcement`, { announcement })
}

/** 赛前延迟开赛：开始 / 结束 / 封榜整体后移，比赛时长不变 */
export function delayTeamContestStart(
  teamId: string,
  contestId: string,
  minutes: number,
): Promise<ContestSummary> {
  return apiRequest('POST', `/teams/${teamId}/contests/${contestId}/delay-start`, { minutes })
}

export function extendTeamContest(
  teamId: string,
  contestId: string,
  endTime: string,
): Promise<ContestSummary> {
  return apiRequest('POST', `/teams/${teamId}/contests/${contestId}/extend`, { end_time: endTime })
}

export function updateTeamContestFreezeTime(
  teamId: string,
  contestId: string,
  freezeTime: string | null,
): Promise<ContestSummary> {
  return apiRequest('PUT', `/teams/${teamId}/contests/${contestId}/freeze-time`, {
    freeze_time: freezeTime,
  })
}

export function getTeamContestScoreboardShow(
  teamId: string,
  contestId: string,
): Promise<ScoreboardShow> {
  return apiRequest('GET', `/teams/${teamId}/contests/${contestId}/scoreboard-show`)
}
