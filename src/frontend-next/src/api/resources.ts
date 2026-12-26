import { apiRequest } from './http'
import { buildQuery } from '@/utils/query'

export type ResourceKind = 'public' | 'private' | 'inbox' | 'thumbnail' | 'other'
export type ResourceStatus = 'referenced' | 'unreferenced' | 'unknown'

export interface ResourceItem {
  object_key: string
  kind: ResourceKind
  status: ResourceStatus
  reference_count: number
  reference_sources: { source_type: string; count: number }[]
  cleanup_pending: boolean
  can_retry_cleanup: boolean
  can_cleanup: boolean
  size: number | null
  last_modified: string | null
}
export interface ResourceSummary {
  count: number
  bytes: number
  referenced_count: number
  unreferenced_count: number
}
export interface ResourcePage {
  scanned_at: string | null
  references_complete: boolean
  metadata_complete: boolean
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
}) {
  return apiRequest<ResourcePage>('GET', `/admin/resources${buildQuery(query)}`)
}

export function adminPreviewResource(objectKey: string) {
  return apiRequest<ResourcePreview>(
    'GET',
    `/admin/resources/preview${buildQuery({ object_key: objectKey })}`,
  )
}

export function adminCleanupResource(objectKey: string, retry = false) {
  return apiRequest<{ removed: boolean }>('POST', '/admin/resources/cleanup', {
    object_key: objectKey,
    confirm: true,
    ...(retry ? { retry: true } : {}),
  })
}
