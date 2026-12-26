import { codeDraftRequest, type DraftContext, type CloudDraft } from '@/api/codeDrafts'
import { captureSession, isCurrentSession } from '@/api/session'
import { ApiError } from '@/api/http'
import { i18n } from '@/i18n'
import { message } from '@/utils/feedback'
import type { ProblemLanguage } from '@/types'

export interface CloudIdentity {
  uid: string
  problemId: string
  context: DraftContext
  session: ReturnType<typeof captureSession>
}
export interface CloudJob {
  identity: CloudIdentity
  language: ProblemLanguage
  code: string
  ifAbsent?: boolean
  saved: (remote: CloudDraft | null) => void
}
interface Queue {
  pending?: CloudJob
  inflight?: CloudJob
  timer?: ReturnType<typeof setTimeout>
  since: number
  retry: number
  warned: boolean
  onAbort?: () => void
}
const queues = new Map<string, Queue>()
const warnings = new Map<string, number>()
const accepted = new Map<string, { session: CloudIdentity['session']; code: string }>()

export function rememberCloudDraft(identity: CloudIdentity, language: ProblemLanguage, code: string) {
  const key = JSON.stringify([identity.uid, identity.problemId, language])
  accepted.delete(key)
  accepted.set(key, { session: identity.session, code })
  if (accepted.size > 40) accepted.delete(accepted.keys().next().value!)
}

function keyOf(job: CloudJob): string {
  return JSON.stringify([job.identity.uid, job.identity.problemId, job.language])
}

export function queuedDraft(identity: CloudIdentity, language: ProblemLanguage): string | undefined {
  const entry = queues.get(JSON.stringify([identity.uid, identity.problemId, language]))
  const job = entry?.pending ?? entry?.inflight
  if (job && !job.ifAbsent && isCurrentSession(job.identity.session)) return job.code
}

function discard(key: string, queue: Queue) {
  if (queue.timer) clearTimeout(queue.timer)
  queue.onAbort?.()
  if (queues.get(key) === queue) queues.delete(key)
}

function warn(key: string, queue: Queue) {
  if (queue.warned) return
  queue.warned = true
  if (Date.now() - (warnings.get(key) ?? -Infinity) < 60000) return
  warnings.delete(key)
  warnings.set(key, Date.now())
  if (warnings.size > 40) warnings.delete(warnings.keys().next().value!)
  message.warning((i18n.global as unknown as { t: (key: string) => string }).t('app.draftSyncFailed'))
}

function schedule(key: string, queue: Queue, delay?: number) {
  if (queue.timer) clearTimeout(queue.timer)
  if (queue.inflight || !queue.pending || !navigator.onLine) return
  if (!isCurrentSession(queue.pending.identity.session)) { discard(key, queue); return }
  queue.timer = setTimeout(() => { queue.timer = undefined; void send(key, queue) },
    delay ?? Math.max(0, Math.min(2000, 10000 - (Date.now() - queue.since))))
}

async function send(key: string, queue: Queue) {
  const job = queue.pending
  if (!job || queue.inflight || !navigator.onLine || queues.get(key) !== queue) return
  if (!isCurrentSession(job.identity.session)) { discard(key, queue); return }
  queue.pending = undefined
  queue.inflight = job
  try {
    const remote = await codeDraftRequest(job.identity.problemId, job.language, job.identity.context, job.identity.session.token, job.code, job.ifAbsent)
    if (!remote) throw new Error('Missing draft write result')
    if (!isCurrentSession(job.identity.session)) { discard(key, queue); return }
    rememberCloudDraft(job.identity, job.language, remote.code)
    job.saved(remote)
    // Same bytes enqueued while the write was in flight need no second write.
    const newer = queue.pending as CloudJob | undefined
    if (newer?.code === remote.code) { newer.saved(remote); queue.pending = undefined }
    queue.retry = 0
    queue.warned = false
  } catch (error) {
    if (!isCurrentSession(job.identity.session)) { discard(key, queue); return }
    // A newer edit always supersedes the failed request; never retry old bytes.
    queue.pending ??= job
    warn(key, queue)
    const status = error instanceof ApiError ? error.httpStatus : undefined
    if (status && status < 500 && status !== 408 && status !== 429) {
      // Permission, invalid context or quota: keep durable local draft, no retry loop.
      if (queue.pending === job) queue.pending = undefined
    } else {
      queue.retry = Math.min(queue.retry + 1, 4)
    }
  } finally {
    queue.inflight = undefined
    if (queues.get(key) === queue) {
      if (!queue.pending) discard(key, queue)
      else schedule(key, queue, queue.retry ? 2000 * 2 ** (queue.retry - 1) : undefined)
    }
  }
}

export function queueCloudDraft(job: CloudJob) {
  if (!isCurrentSession(job.identity.session)) return
  const key = keyOf(job)
  let queue = queues.get(key)
  if (!queue) {
    const previous = accepted.get(key)
    if (!job.ifAbsent && previous?.code === job.code &&
      previous.session.token === job.identity.session.token && previous.session.version === job.identity.session.version &&
      isCurrentSession(previous.session)) {
      job.saved({ code: job.code, updated_at: '' })
      return
    }
    queue = { since: Date.now(), retry: 0, warned: false }
    const entry = queue
    const signal = job.identity.session.signal
    const abort = () => discard(key, entry)
    signal?.addEventListener('abort', abort, { once: true })
    entry.onAbort = () => signal?.removeEventListener('abort', abort)
    queues.set(key, queue)
  }
  if (!queue.pending) queue.since = Date.now()
  queue.pending = job
  schedule(key, queue)
}

// Pending requests survive workbench navigation, while auth generation is
// rechecked before every request. The editor need not poll for cloud changes.
window.addEventListener('online', () => {
  for (const [key, queue] of queues) schedule(key, queue, 0)
})
