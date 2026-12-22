/**
 * 比赛基本信息表单的字段模型与时间校验（唯一来源）。
 * 后台创建 / 编辑（公开赛）与团队赛创建共用，避免两处表单各写一套校验而漂移。
 */
import type { ContestRuleType, ContestVisibility } from '@/types'

export interface ContestBasicFormState {
  identifierPrompt: string | null
  title: string
  description: string
  logo: string | null
  rule_type: ContestRuleType
  visibility: ContestVisibility
  start: number | null
  end: number | null
  regStart: number | null
  regEnd: number | null
  /** 封榜时间（绝对时刻；null = 不封榜） */
  freezeAt: number | null
}

export type ContestTimeKey = 'start' | 'end' | 'regStart' | 'regEnd'

export const CONTEST_TIME_FIELDS = [
  { key: 'start', label: 'contests.list.startTime' },
  { key: 'end', label: 'contests.list.endTime' },
  { key: 'regStart', label: 'contests.list.regStartTime' },
  { key: 'regEnd', label: 'contests.list.regEndTime' },
] as const

export function createContestBasicForm(): ContestBasicFormState {
  return {
    identifierPrompt: null,
    title: '',
    description: '',
    logo: null,
    rule_type: 'ACM',
    visibility: 'listed',
    start: null,
    end: null,
    regStart: null,
    regEnd: null,
    freezeAt: null,
  }
}

export type ContestTimesError =
  | 'contests.wizard.needTimes'
  | 'contests.wizard.timeRangeInvalid'
  | 'contests.wizard.regRangeInvalid'
  | 'contests.wizard.regEndAfterEnd'
  | 'contests.wizard.freezeRangeInvalid'

/**
 * 时间校验（与后端 ContestCreate 同口径）：
 * start < end、regStart <= regEnd、regEnd <= end；封榜时间须晚于开始且不晚于结束。
 * 通过返回 null，失败返回 i18n key，由调用方决定提示方式。
 */
export function validateContestTimes(
  form: ContestBasicFormState,
  options: { checkFreeze?: boolean } = {},
): ContestTimesError | null {
  if (form.start == null || form.end == null || form.regStart == null || form.regEnd == null) {
    return 'contests.wizard.needTimes'
  }
  if (form.start >= form.end) return 'contests.wizard.timeRangeInvalid'
  if (form.regStart > form.regEnd) return 'contests.wizard.regRangeInvalid'
  if (form.regEnd > form.end) return 'contests.wizard.regEndAfterEnd'
  if (
    options.checkFreeze &&
    form.freezeAt != null &&
    (form.freezeAt <= form.start || form.freezeAt > form.end)
  ) {
    return 'contests.wizard.freezeRangeInvalid'
  }
  return null
}