import { nextTick, onScopeDispose, watch, type Ref } from 'vue'
import { useDebounceFn } from '@vueuse/core'

import { readPreferredLanguage, savePreferredLanguage } from '@/composables/usePreferredLanguage'
import { useUserStore } from '@/stores/user'
import { choices } from '@/constants/languages'
import type { LanguageScope, ProblemLanguage } from '@/types'

/**
 * 题目代码本地草稿：按「用户 + 题目 + 语言」持久化到 localStorage。
 *
 * 解决「提交后返回 / 切换页面代码丢失」：进入页面 restore() 恢复，
 * 编辑防抖写入；切换语言先存旧语言草稿再载入新语言草稿（无则清空）。
 * LRU 清理避免无限占用（后端 user_code_drafts 已于迁移 0008 移除，故走本地）。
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
    // 配额 / 隐私模式：静默降级为不持久化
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
  const evicted = index.splice(MAX_ENTRIES)
  for (const e of evicted) safeRemove(e.key)
  safeSet(INDEX_KEY, JSON.stringify(index))
}

interface DraftIdentity {
  uid: string
  problemId: string
}
interface DraftSnapshot extends DraftIdentity {
  language: string
  code: string
}
interface DraftBranch {
  code: string
  updatedAt: number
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
      try { at = Number(JSON.parse(safeGet(key) ?? '{}').updatedAt) || 0 }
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
}) {
  const userStore = useUserStore()
  // Every document/workbench instance writes its own branch. A duplicated tab
  // can inherit sessionStorage pointers, but can never inherit a writer ID.
  const writerId = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`
  const baseline = new Map<string, string | null>()
  let restoring = false
  let activeIdentity: DraftIdentity | undefined
  let pending: DraftSnapshot | undefined

  const currentIdentity = (): DraftIdentity => ({
    uid: userStore.user?.id ?? 'guest',
    problemId: opts.problemId(),
  })

  function capture(lang: string): DraftSnapshot {
    return { ...(activeIdentity ?? currentIdentity()), language: lang, code: opts.code.value }
  }

  function readDraft(identity: DraftIdentity, lang: string): string {
    const key = codeKey(identity, lang)
    const canonical = safeGet(key)
    // Same-tab reload wins over the shared default, even after a second tab
    // changes both its code and language. Fresh tabs use the most recent branch.
    const own = readBranch(readSession(key + '.branch'), key)
    baseline.set(key, own?.code ?? canonical)
    if (own) return own.code
    const shared = readBranch(safeGet(key + '.latestBranch'), key)
    if (shared) {
      // Retain compatibility with an older open frontend writing the legacy
      // key after this release. A newer legacy save for this language wins.
      try {
        const meta = JSON.parse(safeGet(metaKey(identity)) ?? '{}')
        if (meta.language === lang && meta.updatedAt > shared.updatedAt) return canonical ?? ''
      } catch { /* malformed legacy meta */ }
      return shared.code
    }
    return canonical ?? ''
  }

  function saveDraft(draft: DraftSnapshot): void {
    if (!draft.problemId) return
    const key = codeKey(draft, draft.language)
    const branch = branchPrefix(key) + writerId
    const updatedAt = Date.now()
    if (safeGet(branch) === null) trimBranches(branch, MAX_ENTRIES - 1)
    const stored = safeSet(branch, JSON.stringify({ code: draft.code, updatedAt }))
    if (stored) {
      writeSession(key + '.branch', branch)
      safeSet(key + '.latestBranch', branch)
    }

    // The old raw key remains a backward-compatible default. Never overwrite
    // it after another editor changed it since this tab loaded/saved it.
    // Independent branch writes above also preserve both values if browser
    // processes interleave these compare/write operations.
    const current = safeGet(key)
    const expected = baseline.has(key) ? baseline.get(key) : current
    const canonicalSaved = (current === expected || current === draft.code)
      && safeSet(key, draft.code)
    if (canonicalSaved) {
      baseline.set(key, draft.code)
      touchIndex(key)
      if (!stored) removeSession(key + '.branch')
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
    if (draft) saveDraft(draft)
  }
  // Preserve the normal 400 ms debounce; capture identity/code/language now
  // so a remote-account invalidation or route change cannot relabel the save.
  const debouncedSave = useDebounceFn(flushPending, 400)
  window.addEventListener('pagehide', flushPending)
  onScopeDispose(() => {
    window.removeEventListener('pagehide', flushPending)
    flushPending()
  })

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
    opts.code.value = readDraft(activeIdentity, lang)
    nextTick(() => {
      restoring = false
    })
  }

  watch(opts.code, () => {
    if (!restoring) {
      pending = capture(opts.language.value)
      debouncedSave()
    }
  }, { flush: 'sync' })

  watch(opts.language, (newLang, oldLang) => {
    if (restoring || newLang === oldLang) return
    savePreferredLanguage(newLang)
    // As before, language switches save the old code immediately. Consume any
    // pending timer so it cannot save that code as the newly selected language.
    pending = undefined
    saveDraft(capture(oldLang))
    restoring = true
    opts.code.value = readDraft(activeIdentity ?? currentIdentity(), newLang)
    saveDraft(capture(newLang))
    nextTick(() => {
      restoring = false
    })
  })

  return { restore }
}
