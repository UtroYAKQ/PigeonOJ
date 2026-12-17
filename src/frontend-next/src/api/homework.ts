import { apiRequest } from './http'
import type { PageResult, ProblemDetail, SelfTestResult, Submission } from '@/types'

export interface HomeworkForm {
  title: string
  instructions: string
  set_id: string
  starts_at: string | null
  due_at: string
  allow_late: boolean
  show_editorial: boolean
}
export interface Homework extends HomeworkForm {
  id: string
  starts_at: string
}
export interface Progress {
  user_id: string
  nickname: string
  solved: string[]
  scores: Record<string, number>
  feedback: string | null
  late: boolean
}
export interface HomeworkDetail extends Homework {
  can_manage: boolean
  can_submit: boolean
  problems: { id: string; title: string }[]
  members: Progress[]
}

export function homeworkApi(teamId: string, taskId = '') {
  const root = `/teams/${teamId}/homeworks`
  const task = `${root}/${taskId}`
  return {
    list: (page: number) => apiRequest<PageResult<Homework>>('GET', `${root}?page=${page}`),
    create: (body: HomeworkForm) => apiRequest<Homework>('POST', root, body),
    detail: () => apiRequest<HomeworkDetail>('GET', task),
    problem: (pid: string) => apiRequest<ProblemDetail>('GET', `${task}/problems/${pid}`),
    run: (pid: string, body: { language: string; code: string; input?: string }) =>
      apiRequest<SelfTestResult>('POST', `${task}/problems/${pid}/run-code`, body),
    submit: (pid: string, body: { language: string; code: string }) =>
      apiRequest<{ submission_id: string }>('POST', `${task}/problems/${pid}/submissions`, body),
    attempts: (uid: string, page: number) =>
      apiRequest<PageResult<Submission>>('GET', `${task}/members/${uid}/submissions?page=${page}`),
    submission: (sid: string) => apiRequest<Submission>('GET', `${task}/submissions/${sid}`),
    feedback: (uid: string, feedback: string) =>
      apiRequest<null>('PUT', `${task}/members/${uid}/feedback`, { feedback }),
  }
}
