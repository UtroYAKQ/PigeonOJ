import type { TagType } from '@/constants/dict'
import type { SubmissionContextType } from '@/types'

/** 提交入口的名称与徽标：个人历史、评测结果及后台筛选共用。 */
export const SUBMISSION_CONTEXT_META = {
  global: { labelKey: 'admin.submissions.scopeGlobal', tone: 'info' },
  team: { labelKey: 'admin.submissions.scopeTeam', tone: 'primary' },
  org: { labelKey: 'admin.submissions.scopeOrg', tone: 'warning' },
  personal: { labelKey: 'admin.submissions.scopePersonal', tone: 'info' },
} satisfies Record<SubmissionContextType, { labelKey: string; tone: TagType }>

export const SUBMISSION_CONTEXT_VALUES = Object.keys(SUBMISSION_CONTEXT_META) as SubmissionContextType[]
