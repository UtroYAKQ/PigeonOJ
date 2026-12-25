import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useMediaQuery } from '@vueuse/core'

/** 同一套成绩矩阵：短数字不扩张；有题列时限制矩阵宽度，无题列时文字列填满容器。 */
export function useScoreboardTracks(problemCount: MaybeRefOrGetter<number>) {
  const narrow = useMediaQuery('(max-width: 639px)')
  return computed(() => {
    const hasProblems = toValue(problemCount) > 0
    const nameMin = narrow.value ? 126 : 172
    const nameMax = narrow.value ? 152 : 248
    // No metric columns should be squeezed on narrow screens. Unlike a
    // generic list, a metadata-only board may fit well below 640px.
    const rank = 54
    const solved = 64
    const metric = 72
    return {
      metadataMinWidth: `${rank + nameMin + solved + metric}px`,
      setMetadataMinWidth: `${rank + nameMin + metric}px`,
      rank: `${rank}px`,
      name: hasProblems ? { minWidth: nameMin, maxWidth: nameMax } : { minWidth: nameMin },
      identifier: hasProblems ? { width: '155px' } : { minWidth: 155 },
      solved: `${solved}px`,
      metric: `${metric}px`,
      problem: { minWidth: 68, maxWidth: 148 },
      scoreOnly: { minWidth: 58, maxWidth: 128 },
    }
  })
}
