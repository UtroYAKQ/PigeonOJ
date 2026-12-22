import { computed } from 'vue'
import { useMediaQuery } from '@vueuse/core'

/** 同一套成绩矩阵：短数字不扩张，选手名适度加宽，其余空间由各题等分。 */
export function useScoreboardTracks() {
  const narrow = useMediaQuery('(max-width: 639px)')
  return computed(() => ({
    rank: '54px',
    name: narrow.value ? { minWidth: 126, maxWidth: 152 } : { minWidth: 172, maxWidth: 248 },
    solved: '64px',
    metric: '72px',
    problem: { minWidth: 68, maxWidth: 148 },
    scoreOnly: { minWidth: 58, maxWidth: 128 },
  }))
}
