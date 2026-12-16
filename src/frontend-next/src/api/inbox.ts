import { apiRequest, httpClient, requestUpload } from './http'
import type { PageResult } from '@/types'

export interface Person {
  id: string
  nickname: string
  avatar_url: string | null
}
export interface Letter {
  image_count: number
  id: string
  sender_id: string
  content: string | null
  created_at: string
}
export interface Thread {
  peer: Person
  latest: Letter
  unread: number
}
export interface History {
  peer: Person
  blocked: boolean
  waiting_reply: boolean
  is_following: boolean
  is_followed_by: boolean
  items: Letter[]
}
export interface Counts {
  interaction: number
  private_message: number
  system: number
  total: number
}
export type Kind = 'solution_comment' | 'plaza_comment' | 'comment_reply'
export type Settings = Record<Kind, boolean> & { receive: 'all' | 'following' | 'none' }
export interface Notice {
  id: string
  kind: Kind
  author: Person | null
  created_at: string
  read_at: string | null
  deleted: boolean
  title: string | null
  content: string | null
  problem_id: string | null
  target_id: string | null
  comment_id: string | null
}
export interface SystemNotice {
  id: string
  kind:
    | 'team_join_approved'
    | 'team_join_rejected'
    | 'report_handled'
    | 'report_ignored'
    | 'system_notice'
  created_at: string
  read_at: string | null
  title: string | null
  content: string | null
  team_id: string | null
  report_type: string | null
}
interface Location {
  page: number
  parent_id: string | null
  reply_page: number
}
const get = <T>(path: string) => apiRequest<T>('GET', '/inbox/' + path)
const chat = (id: string) => 'conversations/' + encodeURIComponent(id)
export const inbox = {
  system: (page: number, unread: boolean) =>
    get<PageResult<SystemNotice>>('system?page=' + page + '&unread=' + unread),
  readSystem: (id?: string) => apiRequest('POST', '/inbox/system/read' + (id ? '?nid=' + id : '')),
  publish: (title: string, content: string) =>
    apiRequest('POST', '/inbox/system', { title, content }),
  counts: () => get<Counts>('unread-count'),
  notices: (page: number, unread: boolean) =>
    get<PageResult<Notice>>('notifications?page=' + page + '&unread=' + unread),
  read: (id?: string) => apiRequest('POST', '/inbox/notifications/read' + (id ? '?nid=' + id : '')),
  locate: (id: string) => get<Location>('comments/' + encodeURIComponent(id)),
  threads: (page: number) => get<PageResult<Thread>>('conversations?page=' + page),
  history: (id: string, after?: string, before?: string) =>
    get<History>(chat(id) + (after ? '?after=' + after : before ? '?before=' + before : '')),
  send: (id: string, content: string, images: File[]) => {
    const form = new FormData()
    form.append('content', content)
    for (const image of images) form.append('images', image, 'image')
    return requestUpload<Letter>('/inbox/' + chat(id), form)
  },
  image: async (id: string, index: number, report: boolean, signal: AbortSignal) => {
    const path = report ? 'reports' : 'messages'
    const response = await httpClient.get<Blob>(
      `/inbox/${path}/${encodeURIComponent(id)}/images/${index}`,
      { responseType: 'blob', signal },
    )
    return response.data
  },
  mark: (id: string) => apiRequest('POST', '/inbox/messages/' + id + '/read'),
  blocks: () => get<Person[]>('blocks'),
  block: (id: string, value: boolean) =>
    apiRequest(value ? 'PUT' : 'DELETE', '/inbox/blocks/' + encodeURIComponent(id)),
  settings: () => get<Settings>('settings'),
  save: (body: Settings) => apiRequest('PUT', '/inbox/settings', body),
}
