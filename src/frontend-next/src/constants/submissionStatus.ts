/** 提交状态展示 / 筛选共用字典（与后端 SubmissionStatus 对齐；ok = 自测运行成功） */
import type { SubmissionStatus } from '@/types'

/** 全部提交状态：筛选下拉与详情展示共用，新增后端状态时必须同步此列表 */
export const SUBMISSION_STATUS_VALUES: SubmissionStatus[] = [
  'pending',
  'judging',
  'accepted',
  'wrong_answer',
  'time_limit_exceeded',
  'memory_limit_exceeded',
  'output_limit_exceeded',
  'runtime_error',
  'compile_error',
  'system_error',
]

/** 提交/测试点状态 → n-tag type 映射（详情提交历史与结果页测试点表共用） */
export function submissionStatusTagType(status?: string): 'success' | 'info' | 'warning' | 'error' {
  if (status === 'accepted' || status === 'ok') return 'success'
  if (status === 'pending' || status === 'judging') return 'info'
  if (status === 'wrong_answer') return 'warning'
  return 'error'
}
