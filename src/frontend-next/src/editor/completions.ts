// 竞赛向代码补全：为 C++17 / Python3.12 / Java21 提供常用关键字、标准库 API 与成员方法补全。
// 通过 CodeMirror 6 autocompletion 扩展接入，纯前端、零新依赖。
//
// 两档能力：
//  1) 关键字 / 标准库 API / 文档词：基于词典 + 文档扫描。
//  2) 成员方法（a. ）：声明扫描式类型推断。用正则扫当前文件里的 `Type name` 声明，建一张
//     「变量名 -> 容器类型」映射；输入 `a.` 时按 a 的实际类型只弹对应方法表，未知类型回退全部方法。
import type {
  Completion,
  CompletionContext,
  CompletionResult,
  CompletionSource,
} from '@codemirror/autocomplete'
import type { Text } from '@codemirror/state'
import {
  type CompletionEntry,
  type EntryKind,
  type LangKey,
  cppCompletions,
  javaCompletions,
  METHOD_TABLES,
  PRESET_RECEIVERS,
  pythonCompletions,
} from './data'

const KIND_MAP: Record<EntryKind, string> = {
  keyword: 'keyword',
  class: 'class',
  function: 'function',
  module: 'namespace',
  method: 'method',
  constant: 'constant',
}


function baseTypeOf(typeToken: string): string {
  return (
    typeToken
      .replace(/^std::/, '')
      .split('<')[0]
      .split('::')
      .pop() ?? typeToken
  )
}

function scanCpp(text: string): Map<string, string> {
  // 先收集 using 别名：using vi = vector<int>;
  const alias = new Map<string, string>()
  const aliasRe =
    /\busing\s+([A-Za-z_]\w*)\s*=\s*((?:std::)?[A-Za-z_]\w*(?:::\w+)*)\s*(?:<[^;{}()]*>)?\s*;/g
  let am: RegExpExecArray | null
  while ((am = aliasRe.exec(text)) !== null) alias.set(am[1], baseTypeOf(am[2]))
  const known = Object.keys(METHOD_TABLES.cpp)
  const names = Array.from(new Set([...known, ...alias.keys()]))
  const map = new Map<string, string>()
  for (const n of names) {
    const base = alias.get(n) ?? (known.includes(n) ? n : null)
    if (!base) continue
    const re = new RegExp(
      `\\b(?:std::)?${n}\\b\\s*(?:<[^;{}()]*>)?\\s+([A-Za-z_]\\w*)\\s*(?:=|\\(|\\[|;|\\{)`,
      'g',
    )
    let m: RegExpExecArray | null
    while ((m = re.exec(text)) !== null) map.set(m[1], base)
  }
  return map
}

function scanPython(text: string): Map<string, string> {
  const map = new Map<string, string>()
  const known = ['list', 'dict', 'set', 'str', 'tuple']
  const push = (name: string, type: string) => map.set(name, type)
  let m: RegExpExecArray | null
  const reAssign = new RegExp(`\\b([A-Za-z_]\\w*)\\s*=\\s*(${known.join('|')})\\s*\\(`, 'g')
  while ((m = reAssign.exec(text)) !== null) push(m[1], m[2])
  const reAnno = new RegExp(`\\b([A-Za-z_]\\w*)\\s*:\\s*(${known.join('|')})\\b`, 'g')
  while ((m = reAnno.exec(text)) !== null) push(m[1], m[2])
  const reList = /\b([A-Za-z_]\w*)\s*=\s*\[\]/g
  while ((m = reList.exec(text)) !== null) push(m[1], 'list')
  const reDict = /\b([A-Za-z_]\w*)\s*=\s*\{\}/g
  while ((m = reDict.exec(text)) !== null) push(m[1], 'dict')
  return map
}

function scanJava(text: string): Map<string, string> {
  const map = new Map<string, string>()
  const modifiers =
    '(?:private |protected |public |static |final |volatile |transient |synchronized )*'
  for (const type of Object.keys(METHOD_TABLES.java)) {
    const re = new RegExp(
      `\\b${modifiers}(?:[A-Za-z_][\\w.]*)?\\s*${type}\\s*(?:<[^;{}()]*>)?\\s+([A-Za-z_]\\w*)\\s*(?:=|;)`,
      'g',
    )
    let m: RegExpExecArray | null
    while ((m = re.exec(text)) !== null) map.set(m[1], type)
  }
  return map
}

const SCANNERS: Record<LangKey, (text: string) => Map<string, string>> = {
  cpp: scanCpp,
  python: scanPython,
  java: scanJava,
}

// OJ 高频 API：补全时提升排序，写题时最先出现
const OJ_BOOST = new Set([
  'cin', 'cout', 'scanf', 'printf', 'ios', 'sync_with_stdio', 'tie',
  'priority_queue', 'unordered_map', 'unordered_set', 'sort', 'lower_bound', 'upper_bound',
  'input', 'print', 'sys', 'stdin', 'readline', 'range', 'len', 'map', 'list',
  'Scanner', 'BufferedReader', 'System', 'println', 'Math', 'parseInt',
])

// C++ 标准头（含竞赛常用的 bits/stdc++.h）
const CPP_HEADERS = [
  'bits/stdc++.h',
  'iostream', 'cstdio', 'cstring', 'cmath', 'algorithm', 'vector', 'string',
  'map', 'set', 'unordered_map', 'unordered_set', 'queue', 'stack', 'deque',
  'list', 'array', 'bitset', 'numeric', 'functional', 'tuple', 'utility',
  'iomanip', 'sstream', 'climits', 'cstdint', 'cstdlib', 'cctype', 'ctime',
  'memory', 'complex', 'random',
]

// C++ 头文件候选预计算（bits/stdc++.h 置顶）
const CPP_HEADER_OPTIONS: Completion[] = CPP_HEADERS.map((header) => ({
  label: header,
  type: 'namespace',
  detail: 'C++ header',
  boost: header === 'bits/stdc++.h' ? 1 : 0,
}))

// 文档词缓存：同一份 doc 在一次补全会话里可能被多次查询，WeakMap 复用避免重复全文扫描
const wordCache = new WeakMap<Text, string[]>()
const WORD_SCAN_LIMIT = 100_000

function collectWords(doc: Text): string[] {
  const cached = wordCache.get(doc)
  if (cached) return cached
  const text =
    doc.length > WORD_SCAN_LIMIT ? doc.slice(0, WORD_SCAN_LIMIT).toString() : doc.toString()
  const seen = new Set<string>()
  const re = /[A-Za-z_][A-Za-z0-9_]*/g
  let match: RegExpExecArray | null
  while ((match = re.exec(text)) !== null) {
    if (match[0].length >= 3) seen.add(match[0])
  }
  const words = Array.from(seen).slice(0, 400)
  wordCache.set(doc, words)
  return words
}

function buildWordSuggestions(words: string[], exclude: Set<string>): Completion[] {
  return words
    .filter((word) => !exclude.has(word))
    .map((word) => ({ label: word, type: 'text' }))
}

// 词典只做一次到补全项的映射，避免每次输入都重建上千项
function toCompletionOptions(entries: CompletionEntry[]): Completion[] {
  return entries.map((entry) => ({
    label: entry.label,
    type: KIND_MAP[entry.kind],
    detail: entry.detail,
    info: entry.documentation,
    boost: OJ_BOOST.has(entry.label) ? 1 : undefined,
  }))
}

const ENTRY_OPTIONS: Record<LangKey, Completion[]> = {
  cpp: toCompletionOptions(cppCompletions),
  python: toCompletionOptions(pythonCompletions),
  java: toCompletionOptions(javaCompletions),
}

// 成员类型扫描按 doc 缓存：同一次补全会话里重复触发 `.` 不重复扫全文
const scanCache = new WeakMap<Text, Partial<Record<LangKey, Map<string, string>>>>()

function scanDoc(lang: LangKey, doc: Text): Map<string, string> {
  let perDoc = scanCache.get(doc)
  if (!perDoc) {
    perDoc = {}
    scanCache.set(doc, perDoc)
  }
  return (perDoc[lang] ??= SCANNERS[lang](
    doc.length > WORD_SCAN_LIMIT ? doc.slice(0, WORD_SCAN_LIMIT).toString() : doc.toString(),
  ))
}

function makeCompletionSource(lang: LangKey, baseOptions: Completion[]): CompletionSource {
  // 预计算词典标签，供文档词去重
  const curatedLabels = new Set(baseOptions.map((option) => option.label))
  return (context: CompletionContext): CompletionResult | null => {
    const { state, pos } = context
    const line = state.doc.lineAt(pos)
    const linePrefix = line.text.slice(0, pos - line.from)
    // C++ 头文件：#include < 后只弹标准头，避免和普通补全混杂
    if (lang === 'cpp') {
      const include = /#\s*include\s*<([\w./+-]*)$/.exec(linePrefix)
      if (include) {
        const partial = include[1]
        const options = CPP_HEADER_OPTIONS.filter((header) => header.label.startsWith(partial))
        if (options.length) return { from: pos - partial.length, options }
      }
    }
    // 成员访问：a. 或 a.part（支持多级链 System.out.）
    const member = /([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.\s*(\w*)$/.exec(linePrefix)
    if (member) {
      const receiver = member[1]
      const partial = member[2]
      const from = pos - partial.length
      // 预置接收者：System.out / Math / Arrays / Collections 等
      const preset = PRESET_RECEIVERS[lang]?.[receiver]
      if (preset) {
        return {
          from,
          options: preset.map((m) => ({ label: m, type: 'method', detail: receiver })),
        }
      }
      // 普通局部变量：声明扫描推断类型。推断不到则不要乱弹（避免 System. 等无关列表）
      const typeName =
        receiver.split('.').length === 1 ? scanDoc(lang, state.doc).get(receiver) : undefined
      const methodList = typeName ? METHOD_TABLES[lang][typeName] : undefined
      if (!methodList) return null
      return {
        from,
        options: methodList.map((m) => ({ label: m, type: 'method', detail: typeName })),
      }
    }

    // 常规路径：关键字 / 标准库 API / 文档词
    const word = context.matchBefore(/\w*/)
    if (!word) return null
    if (word.from === word.to && !context.explicit) return null
    return {
      from: word.from,
      options: baseOptions.concat(buildWordSuggestions(collectWords(state.doc), curatedLabels)),
    }
  }
}

export function problemCompletionSource(lang: LangKey): CompletionSource {
  return makeCompletionSource(lang, ENTRY_OPTIONS[lang])
}
