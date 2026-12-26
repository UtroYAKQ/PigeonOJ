import { onScopeDispose, watch, type Ref } from 'vue'
import { useDebounceFn } from '@vueuse/core'

import { readPreferredLanguage, savePreferredLanguage } from '@/composables/usePreferredLanguage'
import { codeDraftRequest, type DraftContext } from '@/api/codeDrafts'
import { captureSession, isCurrentSession } from '@/api/session'
import { queueCloudDraft, queuedDraft, rememberCloudDraft, type CloudIdentity } from '@/composables/cloudDraftQueue'
import { i18n } from '@/i18n'
import { message } from '@/utils/feedback'
import { useUserStore } from '@/stores/user'
import { choices } from '@/constants/languages'
import type { LanguageScope, ProblemLanguage } from '@/types'

/**
 * 题目代码本地草稿：按「用户 + 题目 + 语言」持久化到 localStorage。
 *
 * 解决「提交后返回 / 切换页面代码丢失」：进入页面 restore() 恢复，
 * 编辑防抖写入；切换语言先存旧语言草稿再载入新语言草稿（无则清空）。
 * 保留本地分支和离线草稿；已认证非虚拟题另同步至账号云草稿。
 */

const INDEX_KEY = 'pigeonoj.codeDrafts.index'
const MAX_ENTRIES = 40
const BRANCH_PREFIX = 'pigeonoj.codeDraftBranch.'

function safeGet(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}
function safeSet(key: string, value: string): boolean {
  try {
    localStorage.setItem(key, value)
    return true
  } catch {
    // 使用调用方的降级路径，并在真实编辑未能持久化时提示。
    return false
  }
}
function safeRemove(key: string): void {
  try {
    localStorage.removeItem(key)
  } catch {
    // 忽略
  }
}

interface IndexEntry {
  key: string
  updatedAt: number
}

function readIndex(): IndexEntry[] {
  const raw = safeGet(INDEX_KEY)
  if (!raw) return []
  try {
    const arr = JSON.parse(raw)
    return Array.isArray(arr) ? arr : []
  } catch {
    return []
  }
}

/** 记录最近写入并做 LRU 清理，超出上限的旧草稿直接删除 */
function touchIndex(key: string): void {
  const index = readIndex().filter((e) => e.key !== key)
  index.unshift({ key, updatedAt: Date.now() })
  const retained: IndexEntry[] = []
  for (const entry of index) {
    if (retained.length < MAX_ENTRIES || readRawPending(entry.key, safeGet(entry.key))) retained.push(entry)
    else { safeRemove(entry.key); safeRemove(rawPendingKey(entry.key)) }
  }
  safeSet(INDEX_KEY, JSON.stringify(retained))
}

interface DraftIdentity {
  uid: string
  problemId: string
  cloud?: CloudIdentity
}
interface DraftSnapshot extends DraftIdentity {
  language: string
  code: string
}
interface DraftBranch {
  code: string
  updatedAt: number
  cloudPending?: string
  cloudIfAbsent?: boolean
}
interface PendingMarker {
  branch: string
  marker: string
  ifAbsent?: boolean
  raw?: boolean
}
interface RawPending {
  marker: string
  fingerprint: string
  updatedAt: number
  ifAbsent?: boolean
}
function rawPendingKey(key: string): string { return key + '.cloudPending' }
// Small fingerprint over the complete UTF-16 string, including its length;
// this marker is a local integrity check, not an authorization credential.
function fingerprint(code: string): string {
  let a = 2166136261
  let b = 0x9e3779b9
  for (let i = 0; i < code.length; i++) {
    const c = code.charCodeAt(i)
    a = Math.imul(a ^ c, 16777619)
    b = Math.imul(b ^ c, 0x85ebca6b)
  }
  return `${code.length}:${a >>> 0}:${b >>> 0}`
}
function readRawPending(key: string, code: string | null): RawPending | null {
  if (code === null) return null
  try {
    const raw = JSON.parse(safeGet(rawPendingKey(key)) ?? 'null')
    return typeof raw?.marker === 'string' && typeof raw.updatedAt === 'number'
      && raw.fingerprint === fingerprint(code) ? raw : null
  } catch { return null }
}
function clearPending(key: string, item: PendingMarker, code: string): void {
  if (item.raw) {
    const old = readRawPending(key, safeGet(key))
    if (old?.marker === item.marker && old.fingerprint === fingerprint(code)) safeRemove(rawPendingKey(key))
  } else {
    const old = readBranch(item.branch, key)
    if (old?.cloudPending === item.marker && old.code === code) {
      safeSet(item.branch, JSON.stringify({ code: old.code, updatedAt: old.updatedAt }))
    }
  }
}
function codeKey(draft: DraftIdentity, language: string): string {
  return `pigeonoj.codeDraft.${draft.uid}.${draft.problemId}.${language}`
}
function metaKey(draft: DraftIdentity): string {
  return `pigeonoj.codeDraftMeta.${draft.uid}.${draft.problemId}`
}
function branchPrefix(key: string): string {
  return BRANCH_PREFIX + key.slice('pigeonoj.codeDraft.'.length) + '.'
}
function readBranch(key: string | null, base: string): DraftBranch | null {
  if (!key?.startsWith(branchPrefix(base))) return null
  try {
    const raw = safeGet(key)
    if (!raw) return null
    const branch = JSON.parse(raw)
    return typeof branch?.code === 'string' && typeof branch.updatedAt === 'number' ? branch : null
  } catch {
    return null
  }
}
function readSession(key: string): string | null {
  try { return window.sessionStorage.getItem(key) }
  catch { return null }
}
function removeSession(key: string): void {
  try { window.sessionStorage.removeItem(key) }
  catch { /* unavailable storage */ }
}
function writeSession(key: string, value: string): void {
  try { window.sessionStorage.setItem(key, value) }
  catch { /* localStorage default remains available, if permitted. */ }
}
function trimBranches(keep: string, limit: number): void {
  // Branch keys are independent across documents; no racy shared read/modify/
  // write index for branch content. Scan only when opening a new branch.
  try {
    const entries: Array<{ key: string; at: number }> = []
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i)
      if (!key?.startsWith(BRANCH_PREFIX) || key === keep) continue
      let at = 0
      try {
        const branch = JSON.parse(safeGet(key) ?? '{}')
        if (branch.cloudPending) continue // never evict unsent code to make room for a clean snapshot
        at = Number(branch.updatedAt) || 0
      }
      catch { /* invalid entries sort first for eviction */ }
      entries.push({ key, at })
    }
    entries.sort((a, b) => b.at - a.at)
    for (const entry of entries.slice(limit)) {
      const logical = entry.key.slice(BRANCH_PREFIX.length, entry.key.lastIndexOf('.'))
      const latest = `pigeonoj.codeDraft.${logical}.latestBranch`
      if (safeGet(latest) === entry.key) safeRemove(latest)
      safeRemove(entry.key)
    }
  } catch {
    /* unavailable storage */
  }
}

export function useCodeDraft(opts: {
  problemId: () => string
  code: Ref<string>
  language: Ref<ProblemLanguage>
  cloud?: () => DraftContext | null
}) {
  const userStore = useUserStore()
  // Every document/workbench instance writes its own branch. A duplicated tab
  // can inherit sessionStorage pointers, but can never inherit a writer ID.
  const writerId = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`
  const baseline = new Map<string, string | null>()
  let restoring = false
  let activeIdentity: DraftIdentity | undefined
  let pending: DraftSnapshot | undefined
  let version = 0
  let saveSequence = 0
  let disposed = false
  let hydrateRetry: (() => void) | undefined
  let storageWarned = false

  function warnStorageFailure() {
    if (storageWarned) return
    storageWarned = true
    message.warning((i18n.global as unknown as { t: (key: string) => string }).t('app.draftStorageFailed'))
  }

  const currentIdentity = (): DraftIdentity => {
    const uid = userStore.user?.id ?? 'guest'
    const problemId = opts.problemId()
    const context = opts.cloud?.()
    let cloud: CloudIdentity | undefined
    if (uid !== 'guest' && userStore.token && problemId && context && !problemId.includes('.')) {
      try {
        cloud = { uid, problemId, context, session: captureSession(userStore.token) }
      } catch { /* invalidated tab remains local-only */ }
    }
    return { uid, problemId, cloud }
  }

  function capture(lang: string): DraftSnapshot {
    return { ...(activeIdentity ?? currentIdentity()), language: lang, code: opts.code.value }
  }

  function readDraft(identity: DraftIdentity, lang: string): { code: string; exists: boolean; unsent?: PendingMarker } {
    const key = codeKey(identity, lang)
    const canonical = safeGet(key)
    // Same-tab reload wins over the shared default, even after a second tab
    // changes both its code and language. Fresh tabs use the most recent branch.
    const ownKey = readSession(key + '.branch')
    const own = readBranch(ownKey, key)
    baseline.set(key, own?.code ?? canonical)
    if (own) return { code: own.code, exists: true, unsent: ownKey && own.cloudPending ? { branch: ownKey, marker: own.cloudPending, ifAbsent: own.cloudIfAbsent } : undefined }
    const sharedKey = safeGet(key + '.latestBranch')
    const shared = readBranch(sharedKey, key)
    const rawPending = readRawPending(key, canonical)
    if (rawPending && canonical !== null && (!shared || rawPending.updatedAt >= shared.updatedAt)) {
      return { code: canonical, exists: true, unsent: { branch: key, raw: true, marker: rawPending.marker, ifAbsent: rawPending.ifAbsent } }
    }
    if (shared) {
      // Retain compatibility with an older open frontend writing the legacy
      // key after this release. A newer legacy save for this language wins.
      try {
        const meta = JSON.parse(safeGet(metaKey(identity)) ?? '{}')
        if (meta.language === lang && meta.updatedAt > shared.updatedAt) return { code: canonical ?? '', exists: canonical !== null }
      } catch { /* malformed legacy meta */ }
      return { code: shared.code, exists: true, unsent: sharedKey && shared.cloudPending ? { branch: sharedKey, marker: shared.cloudPending, ifAbsent: shared.cloudIfAbsent } : undefined }
    }
    return { code: canonical ?? '', exists: canonical !== null }
  }

  function saveDraft(draft: DraftSnapshot, sync = false, prior?: PendingMarker, ifAbsent = false, remoteAccepted?: (code: string) => void): void {
    if (!draft.problemId) return
    const key = codeKey(draft, draft.language)
    const branch = branchPrefix(key) + writerId
    const updatedAt = Date.now()
    if (safeGet(branch) === null) trimBranches(branch, MAX_ENTRIES - 1)
    const cloudPending = sync && draft.cloud ? writerId + ":" + String(++saveSequence) : undefined
    const stored = safeSet(branch, JSON.stringify({ code: draft.code, updatedAt, cloudPending, cloudIfAbsent: ifAbsent || undefined }))
    if (stored) {
      writeSession(key + '.branch', branch)
      safeSet(key + '.latestBranch', branch)
      // A successfully persisted replacement owns the unsent marker; the
      // original branch bytes remain as a local recovery copy.
      if (prior && (prior.raw || prior.branch !== branch)) clearPending(key, prior, draft.code)
    }

    // The old raw key remains a backward-compatible default. Never overwrite
    // it after another editor changed it since this tab loaded/saved it.
    // Independent branch writes above also preserve both values if browser
    // processes interleave these compare/write operations.
    const current = safeGet(key)
    const expected = baseline.has(key) ? baseline.get(key) : current
    const canonicalSaved = (current === expected || current === draft.code)
      && safeSet(key, draft.code)
    let rawMarked = false
    if (canonicalSaved) {
      baseline.set(key, draft.code)
      if (!stored) removeSession(key + '.branch')
      // Only the raw fallback needs a separate pending marker. Never mark a
      // canonical key that belongs to a different editor or account.
      if (!stored && cloudPending) {
        rawMarked = safeSet(rawPendingKey(key), JSON.stringify({
          marker: cloudPending, fingerprint: fingerprint(draft.code), updatedAt, ifAbsent,
        }))
      } else safeRemove(rawPendingKey(key))
      touchIndex(key)
    }
    if (sync && (!stored && (!canonicalSaved || (cloudPending && !rawMarked)))) warnStorageFailure()
    if (cloudPending && draft.cloud) {
      queueCloudDraft({
        identity: draft.cloud, language: draft.language as ProblemLanguage, code: draft.code, ifAbsent,
        saved: (remote) => {
          clearPending(key, { branch, marker: cloudPending }, draft.code)
          if (rawMarked) clearPending(key, { branch: key, raw: true, marker: cloudPending }, draft.code)
          if (prior) clearPending(key, prior, draft.code)
          if (remote && ifAbsent && remote.code !== draft.code) remoteAccepted?.(remote.code)
        },
      })
    }
    if (stored || canonicalSaved) {
      const meta = JSON.stringify({ language: draft.language, updatedAt })
      safeSet(metaKey(draft), meta)
      writeSession(metaKey(draft), meta)
    }
  }

  function flushPending(): void {
    const draft = pending
    pending = undefined
    if (draft) saveDraft(draft, true)
  }
  // Preserve the normal 400 ms debounce; capture identity/code/language now
  // so a remote-account invalidation or route change cannot relabel the save.
  const debouncedSave = useDebounceFn(flushPending, 400, { maxWait: 8000 })
  window.addEventListener('pagehide', flushPending)
  const retryHydration = () => hydrateRetry?.()
  window.addEventListener('online', retryHydration)
  onScopeDispose(() => {
    disposed = true
    hydrateRetry = undefined
    window.removeEventListener('online', retryHydration)
    window.removeEventListener('pagehide', flushPending)
    flushPending()
  })

  function hydrate(identity: DraftIdentity, lang: ProblemLanguage) {
    const local = readDraft(identity, lang)
    const cloud = identity.cloud
    const requestVersion = ++version
    hydrateRetry = undefined
    const queued = cloud && queuedDraft(cloud, lang)
    opts.code.value = queued ?? local.code
    if (!cloud) return
    const current = () => !disposed && version === requestVersion && activeIdentity === identity
      && opts.language.value === lang && userStore.user?.id === identity.uid
      && isCurrentSession(cloud.session)
    if (queued !== undefined) return
    const applyRemote = (code: string) => {
      if (!current()) return
      restoring = true
      opts.code.value = code
      saveDraft({ ...identity, language: lang, code })
      restoring = false
    }
    if (local.unsent) {
      // A genuine unsent edit survives reload. An interrupted legacy migration
      // retains the conditional flag so it never overwrites an existing draft.
      saveDraft({ ...identity, language: lang, code: local.code }, true, local.unsent,
        local.unsent.ifAbsent, applyRemote)
      return
    }
    const fetchDraft = async () => {
      if (!current()) return
      if (!navigator.onLine) { hydrateRetry = () => void fetchDraft(); return }
      hydrateRetry = undefined
      try {
        const remote = await codeDraftRequest(identity.problemId, lang, cloud.context, cloud.session.token)
        if (!current()) return
        if (remote !== null) {
          rememberCloudDraft(cloud, lang, remote.code)
          applyRemote(remote.code)
        } else if (local.exists) {
          saveDraft({ ...identity, language: lang, code: local.code }, true, undefined, true, applyRemote)
        }
      } catch {
        // Local remains available. Rehydrate only on reconnection and only
        // if this editor has not changed.
        if (current()) hydrateRetry = () => void fetchDraft()
      }
    }
    void fetchDraft()
  }

  /** Restore same-tab language first, then the durable shared default. */
  function restore(scope?: LanguageScope) {
    flushPending()
    activeIdentity = currentIdentity()
    restoring = true
    const allowed = choices(scope)
    let lang: ProblemLanguage = readPreferredLanguage()
    const metaRaw = readSession(metaKey(activeIdentity)) ?? safeGet(metaKey(activeIdentity))
    if (metaRaw) {
      try {
        const meta = JSON.parse(metaRaw)
        if (meta?.language) lang = meta.language
      } catch {
        /* malformed preference */
      }
    }
    if (!allowed.includes(lang)) lang = allowed[0] ?? 'cpp17'
    opts.language.value = lang
    hydrate(activeIdentity, lang)
    restoring = false
  }

  watch(opts.code, () => {
    if (!restoring) {
      version += 1
      hydrateRetry = undefined
      pending = capture(opts.language.value)
      debouncedSave()
    }
  }, { flush: 'sync' })

  watch(opts.language, (newLang, oldLang) => {
    if (restoring || newLang === oldLang) return
    savePreferredLanguage(newLang)
    // As before, language switches save the old code immediately. Consume any
    // pending timer so it cannot save that code as the newly selected language.
    flushPending()
    restoring = true
    activeIdentity ??= currentIdentity()
    hydrate(activeIdentity, newLang)
    const meta = JSON.stringify({ language: newLang, updatedAt: 0 })
    safeSet(metaKey(activeIdentity), meta)
    writeSession(metaKey(activeIdentity), meta)
    restoring = false
  }, { flush: 'sync' })

  return { restore }
}
