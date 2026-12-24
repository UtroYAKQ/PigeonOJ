/**
 * 社区模块类型（docs/contracts.md §11）：题解 / 评论 / 举报 / 广场。
 */

export interface CommunityAuthor {
  id: string
  nickname: string
  avatar_url?: string | null
}

export interface CommunityProblemBrief {
  id: string
  title: string
}

/** 官方题解浏览视图（GET /problems/{id}/editorial） */
export interface EditorialView {
  solution: string | null
  can_manage: boolean
  can_create_solution: boolean
}

export type SolutionStatus = 'published' | 'removed'

export interface SolutionSummary {
  id: string
  problem_id: string
  author: CommunityAuthor
  title: string
  excerpt: string
  status: SolutionStatus
  comment_count: number
  created_at: string
  updated_at: string
}

export interface SolutionDetail extends SolutionSummary {
  content: string
  can_view_comments: boolean
  can_comment: boolean
  can_report: boolean
  can_edit: boolean
  can_remove: boolean
}

export interface AdminSolution {
  id: string
  problem: CommunityProblemBrief
  author: CommunityAuthor
  title: string
  excerpt: string
  status: SolutionStatus
  comment_count: number
  created_at: string
  updated_at: string
}

/** 题解管理详情（含完整正文，管理台与举报详情页共读） */
export interface AdminSolutionDetail extends AdminSolution {
  content: string
}

/** 评论输出（软删占位：content / author 为 null） */
export interface CommentReplyTarget {
  id: string
  author: CommunityAuthor | null
  is_deleted: boolean
}

export interface CommentNode {
  id: string
  parent_id: string | null
  reply_to: CommentReplyTarget | null
  content: string | null
  author: CommunityAuthor | null
  is_deleted: boolean
  created_at: string
  reply_count: number
  replies: CommentNode[]
}

export interface SolutionPayload {
  title: string
  content: string
}

export type CommentTargetType = 'solution' | 'plaza_post'

export interface CommentPayload {
  target_type: CommentTargetType
  target_id: string
  parent_id?: string
  reply_to_id?: string
  content: string
}

export type ReportTargetType = 'solution' | 'plaza_post' | 'comment'

export interface ReportPayload {
  target_type: ReportTargetType
  target_id: string
  reason: string
}

export type PlazaPostStatus = 'published' | 'removed'

export interface PlazaPostSummary {
  id: string
  author: CommunityAuthor
  title: string
  /** 关联题目（可空；比赛进行中该关联分享被过滤 / 拒绝） */
  problem_id?: string | null
  description_excerpt: string
  status: PlazaPostStatus
  created_at: string
  updated_at: string
}

export interface PlazaPostDetail extends PlazaPostSummary {
  description: string | null
}

export interface AdminPlazaPost {
  id: string
  author: CommunityAuthor
  title: string
  problem_id?: string | null
  excerpt: string
  status: PlazaPostStatus
  created_at: string
  updated_at: string
}

/** 广场内容管理详情（含完整说明，管理台与举报详情页共读） */
export interface AdminPlazaPostDetail extends AdminPlazaPost {
  description: string | null
}

export interface PlazaPostPayload {
  title: string
  description: string
  problem_id?: string
}

export interface CommentAdminContext {
  id: string
  target_type: string
  target_id: string
  content: string | null
  is_deleted: boolean
  created_at: string
}