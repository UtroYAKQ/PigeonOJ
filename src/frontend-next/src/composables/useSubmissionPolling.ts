import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/http'
import { message } from '@/utils/feedback'
import type { Submission } from '@/types'

const MAX_POLLS = 150
// 轮询退避：判题初期 2s 足够，长时间运行后降频，减少无意义请求
const POLL_INTERVALS_MS = [2000, 5000, 10000]
const RETRY_DELAYS_MS = [2000, 5000, 10000, 30000]

function isTransientError(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false
  const status = error.httpStatus
  return status === undefined ? error.code === 5000 : [408, 429, 500, 502, 503, 504].includes(status)
}

/**
 * 提交结果轮询：pending/judging 时链式延时刷新（上一次响应后再等），
 * 页面隐藏时暂停，恢复可见时立即补拉一次；组件卸载自动清理。
 * 调用方负责首次 load() 与路由/返回按钮。
 */
export function useSubmissionPolling(
  fetcher: () => Promise<Submission>,
  fetchStatus?: () => Promise<Pick<Submission, 'status'>>,
) {
  const { t } = useI18n()
  const submission = ref<Submission | null>(null)
  const loading = ref(false)
  const pollCount = ref(0)

  let failures = 0
  let generation = 0
  let timer: number | null = null

  const isRunning = computed(
    () => submission.value?.status === 'pending' || submission.value?.status === 'judging',
  )
  const pollingStopped = computed(() => isRunning.value && pollCount.value >= MAX_POLLS)

  function stopTimer(): void {
    if (timer !== null) {
      window.clearTimeout(timer)
      timer = null
    }
  }

  function intervalFor(): number {
    const index = Math.min(Math.floor(pollCount.value / 10), POLL_INTERVALS_MS.length - 1)
    return POLL_INTERVALS_MS[index]
  }

  function canContinue(): boolean {
    return (isRunning.value || failures > 0) && pollCount.value < MAX_POLLS
  }

  function scheduleNextPoll(): void {
    stopTimer()
    if (!canContinue() || document.visibilityState === 'hidden') return
    const wait = failures ? RETRY_DELAYS_MS[Math.min(failures - 1, RETRY_DELAYS_MS.length - 1)] : intervalFor()
    timer = window.setTimeout(() => void load(true), wait)
  }

  async function load(silent = false): Promise<void> {
    stopTimer()
    const current = ++generation
    if (!silent) loading.value = true
    try {
      if (silent && fetchStatus && submission.value && isRunning.value) {
        const { status } = await fetchStatus()
        if (current !== generation) return
        if (status === 'pending' || status === 'judging') {
          failures = 0
          submission.value.status = status
          pollCount.value += 1
          scheduleNextPoll()
          return
        }
      }
      const detail = await fetcher()
      if (current !== generation) return
      failures = 0
      submission.value = detail
      if (isRunning.value && !pollingStopped.value) {
        pollCount.value += 1
        scheduleNextPoll()
      }
    } catch (error) {
      if (current !== generation) return
      const transient = isTransientError(error)
      if (!silent || !transient || failures === 0) {
        message.error(error instanceof Error ? error.message : t('problems.submission.loadFailed'))
      }
      if (transient && (!submission.value || isRunning.value)) {
        failures += 1
        pollCount.value += 1
        scheduleNextPoll()
      } else if (!transient) {
        // 权限已撤销或提交不存在时，不保留旧内容，也不在切回页面时重试。
        failures = 0
        submission.value = null
      }
    } finally {
      if (current === generation) loading.value = false
    }
  }

  function refreshNow(): void {
    failures = 0
    pollCount.value = 0
    void load()
  }

  function onVisibilityChange(): void {
    if (document.visibilityState === 'hidden') {
      stopTimer()
      return
    }
    if (canContinue()) void load(true)
  }

  document.addEventListener('visibilitychange', onVisibilityChange)
  onBeforeUnmount(() => {
    generation += 1
    stopTimer()
    document.removeEventListener('visibilitychange', onVisibilityChange)
  })

  return { submission, loading, pollingStopped, load, refreshNow }
}
