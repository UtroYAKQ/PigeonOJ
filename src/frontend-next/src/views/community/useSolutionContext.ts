import { computed } from 'vue'
import { contextRoot } from '@/router/contextNavigation'
import { useRoute } from 'vue-router'

export function useSolutionContext() {
  const route = useRoute()
  const problemId = computed(() => {
    const raw = route.params.problemId ?? route.params.id
    return raw === undefined || raw === null ? '' : String(raw)
  })
  /** 题目在当前业务上下文中的基路径（去掉 /solutions 及其后段） */
  const problemBase = computed(() => route.path.replace(/\/solutions(?:\/.*)?$/, ''))
  const solutionsBase = computed(() => `${problemBase.value}/solutions`)
  // 从用户主页打开的独立题解没有题解列表，删除或加载失败时回业务根页。
  const fallback = computed(() =>
    !problemId.value && route.meta.context && route.meta.context !== '/user'
      ? contextRoot(route)
      : solutionsBase.value,
  )
  return { problemId, problemBase, solutionsBase, fallback }
}