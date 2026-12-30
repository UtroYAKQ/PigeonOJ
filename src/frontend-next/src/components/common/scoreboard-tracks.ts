import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useMediaQuery } from '@vueuse/core'

/** 成绩矩阵：短数字不扩张；比赛题列共享剩余宽度，题单/作业分数列保留紧凑上限。 */
export function useScoreboardTracks(problemCount: MaybeRefOrGetter<number>) {
  const narrow = useMediaQuery('(max-width: 639px)')
  return computed(() => {
    const count = toValue(problemCount)
    const hasProblems = count > 0
    const nameMin = narrow.value ? 126 : 172
    const nameMax = narrow.value ? 152 : 248
    // No metric columns should be squeezed on narrow screens. Unlike a
    // generic list, a metadata-only board may fit well below 640px.
    const rank = 54
    const solved = 64
    const metric = 72
    const contestName = 128
    const problemMin = 68
    return {
      contestName: `${contestName}px`,
      contestMinWidth: `${rank + contestName + solved + metric + count * problemMin}px`,
      metadataMinWidth: `${rank + nameMin + solved + metric}px`,
      setMetadataMinWidth: `${rank + nameMin + metric}px`,
      rank: `${rank}px`,
      name: hasProblems ? { minWidth: nameMin, maxWidth: nameMax } : { minWidth: nameMin },
      identifier: hasProblems ? { width: '155px' } : { minWidth: 155 },
      solved: `${solved}px`,
      metric: `${metric}px`,
      problem: { minWidth: problemMin },
      scoreOnly: { minWidth: 58, maxWidth: 128 },
    }
  })
}
