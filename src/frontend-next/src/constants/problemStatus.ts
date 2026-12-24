import type { TagType } from '@/constants/dict'

/** 题目状态 → 徽标颜色（列表与详情共用） */
export function problemStatusTone(status?: string, fallback: TagType = 'info'): TagType {
  switch (status) {
    case 'published': return 'success'
    case 'archived': return 'info'
    case 'draft': return 'warning'
    default: return fallback
  }
}

/** 题目状态 → i18n key 映射 */
export const problemStatusLabelKey: Record<string, string> = {
  draft: 'problems.list.statusDraft',
  published: 'problems.list.statusPublished',
  archived: 'problems.list.statusArchived',
}
