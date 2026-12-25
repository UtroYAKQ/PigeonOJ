import { apiRequest } from './http'
import { buildQuery } from '@/utils/query'

export type ResourceKind = 'public' | 'private' | 'inbox' | 'thumbnail' | 'other'
export type ResourceStatus = 'referenced' | 'unreferenced' | 'unknown'

export interface ResourceItem {
  object_key: string
  kind: ResourceKind
  status: ResourceStatus
  size: number
  last_modified: string
}
export interface ResourceSummary {
  count: number
  bytes: number
  referenced_count: number
  unreferenced_count: number
}
export interface ResourcePage {
  scanned_at: string
  scan_complete: boolean
  summary: ResourceSummary
  items: ResourceItem[]
  total: number
  page: number
  page_size: number
}
export interface ResourcePreview {
  content: string | null
  truncated: boolean
  problem_title: string | null
}
export function adminListResources(query: {
  page: number
  page_size: number
  keyword?: string
  kind?: ResourceKind
  status?: ResourceStatus
  refresh?: boolean
}) {
  return apiRequest<ResourcePage>('GET', `/admin/resources${buildQuery(query)}`)
}

export function adminPreviewResource(objectKey: string) {
  return apiRequest<ResourcePreview>(
    'GET',
    `/admin/resources/preview${buildQuery({ object_key: objectKey })}`,
  )
}
