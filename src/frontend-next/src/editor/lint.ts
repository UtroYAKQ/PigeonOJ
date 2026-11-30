// 轻量语法诊断：复用 CodeMirror 语言包自带的 Lezer 解析树，把 ERROR 节点转成 lint 诊断。
// 纯前端、零语言服务，只抓语法结构错误（缺括号 / 缺分号 / 非法 token 等），不做类型检查。
import { linter, type Diagnostic } from '@codemirror/lint'
import { syntaxTree } from '@codemirror/language'
import type { Extension } from '@codemirror/state'

export function syntaxLinter(message: string): Extension {
  return linter(
    (view) => {
      const diagnostics: Diagnostic[] = []
      const docLength = view.state.doc.length
      syntaxTree(view.state).iterate({
        enter(node) {
          if (!node.type.isError) return
          const from = node.from
          const to = node.to > from ? node.to : Math.min(from + 1, docLength)
          diagnostics.push({ from, to, severity: 'error', message })
          // 一个错误节点内部通常还有更多错误标记，外层保留一个即可
          return false
        },
      })
      return diagnostics
    },
    { delay: 300 },
  )
}