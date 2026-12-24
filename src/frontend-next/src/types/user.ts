/**
 * 用户模块类型（docs/contracts.md §4）。
 */

export type UserStatus = 'active' | 'frozen' | 'banned' | 'deleted'

/** 全局角色 code（docs/architecture.md §5；tutor 已随组织化改造下线） */
export type GlobalRoleCode = 'admin' | 'user'

export interface RoleInfo {
  code: GlobalRoleCode
  name: string
  description: string
}

export interface User {
  id: string
  email: string
  email_verified: boolean
  nickname: string
  avatar_url: string | null
  signature: string | null
  affiliation?: string | null
  theme: string // 'light' | 'dark'
  /** 编辑器偏好（CodeMirror 字号 / 字体 / 主题） */
  editor_font_size: number
  editor_font_family: string
  editor_theme: string
  status: UserStatus
  /** 冻结到期时刻（frozen 状态专用；null = 无限期 / 非冻结） */
  frozen_until?: string | null
  last_login_at: string | null
  created_at: string
  updated_at: string
  /** 当前用户的全局角色（管理列表接口按 user_roles 附加；个人接口返回自身角色） */
  roles?: GlobalRoleCode[]
}

/** 按邮箱精确查找的用户摘要（成员 / 管理员选择器，后端仅返回最小公开字段） */
export interface UserLookupItem {
  id: string
  email: string
  nickname: string
  avatar_url: string | null
}

/** 选择器候选：disabled / note 用于提示不可添加原因（如已在组织成员中） */
export interface UserCandidate extends UserLookupItem {
  disabled?: boolean
  note?: string
}

export interface UserSession {
  id: string
  device_info: string | null
  ip_address: string | null
  /** 登录地（ip2region 离线解析：「中国 北京 北京市 移动」；内网「内网IP」；null=解析失败） */
  location: string | null
  user_agent: string | null
  expires_at: string
  revoked_at: string | null
  last_active_at: string | null
  created_at: string
  /** 是否为当前登录会话（仅本人会话列表返回） */
  current?: boolean
  /** 在线中（5 分钟内有活动；服务端判定，与活跃回写节流窗口一致） */
  online?: boolean
}

export interface LoginResult {
  token: string
  user: User
}

/** 更新个人资料载荷（PUT /users/me） */
export interface ProfilePatch {
  nickname?: string
  signature?: string | null
  affiliation?: string | null
  avatar_url?: string | null
  theme?: 'light' | 'dark'
  editor_font_size?: number
  editor_font_family?: string
  editor_theme?: string
}
/** 热力图单日数据（date 为 Asia/Shanghai 本地日 YYYY-MM-DD） */
export interface UserActivityDay {
  date: string
  submissions: number
  accepted: number
}

export interface UserRecentSubmission {
  locked?: boolean
  id: string
  problem_id: string
  problem_title: string | null
  context_type: 'personal' | 'global' | 'team' | 'org'
  submit_type: string
  contest_phase: string | null
  status: string
  language: string
  created_at: string

}

export interface UserTagStat {
  tag: string
  color: string | null
  attempted: number
  solved: number
}

export interface UserLanguageStat {
  language: string
  count: number
}

export interface UserStatsSummary {
  solved_problems: number
  total_submissions: number
  accepted_submissions: number
  pass_rate: number
  active_days: number
  bookmark_count: number
  contest_count: number
}

export interface UserStats {
  summary: UserStatsSummary
  activity: UserActivityDay[]
  tag_stats: UserTagStat[]
  language_stats: UserLanguageStat[]
}

export interface UserSubmissionQuery {
  page?: number
  page_size?: number
}

/** 关注 / 粉丝 / 用户搜索结果项（公开社交字段，不含邮箱与账号状态） */
export interface UserSocialItem {
  id: string
  nickname: string
  avatar_url: string | null
  signature: string | null
  /** 关注发生时间；用户搜索结果为空 */
  followed_at: string | null
  /** 当前 viewer 是否关注该用户 */
  is_following: boolean
  /** 该用户是否关注当前 viewer（用于互相关注 / 回关） */
  is_followed_by: boolean
  is_self: boolean
}

/** 关注 / 取关后的关系状态（目标用户视角的计数） */
export interface FollowState {
  is_following: boolean
  is_followed_by: boolean
  followers_count: number
  following_count: number
}

export interface UserSocialQuery {
  page?: number
  page_size?: number
  keyword?: string
}

/** 对外个人主页资料（GET /users/:id；匿名可访问，仅公开社交字段） */
export interface UserPublicProfile {
  id: string
  nickname: string
  avatar_url: string | null
  signature: string | null
  affiliation?: string | null
  created_at: string
  followers_count: number
  following_count: number
  is_following: boolean
  is_followed_by: boolean
  is_self: boolean
}

/** 对外主页做题汇总（公开聚合，不含错题本 / 参赛等私有统计） */
export interface UserPublicSummary {
  solved_problems: number
  total_submissions: number
  accepted_submissions: number
  pass_rate: number
  active_days: number
}

/** 对外主页题海星图数据（每日提交 / 通过聚合） */
export interface UserPublicActivity {
  summary: UserPublicSummary
  activity: UserActivityDay[]
}

