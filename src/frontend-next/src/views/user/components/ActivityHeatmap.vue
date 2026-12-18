<script setup lang="ts">
import { TooltipHint } from '@/components/ui/tooltip'
/**
 * 写题热力图：近一年 53 周 × 7 天，按每日提交数分 5 档着色。
 * 拆成上下两段（各约半年）渲染，宽度不变时单格尺寸约翻倍，整体更易看清。
 * 纯 CSS 自绘，不引图表库。
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { UserActivityDay } from '@/types'

const props = defineProps<{ activity: UserActivityDay[] }>()

const { t, locale } = useI18n()

interface DayCell {
  key: string
  count: number
  accepted: number
  future: boolean
}

interface WeekColumn {
  key: string
  days: DayCell[]
  monthLabel: string
}

interface MonthMark {
  key: string
  index: number
  label: string
}

interface WeekBlock {
  key: string
  weeks: WeekColumn[]
  marks: MonthMark[]
}

const LEVEL_CLASS = [
  'bg-muted',
  'bg-emerald-500/25',
  'bg-emerald-500/45',
  'bg-emerald-500/70',
  'bg-emerald-500',
]

function dateKey(date: Date): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

const weeks = computed<WeekColumn[]>(() => {
  const map = new Map(props.activity.map((item) => [item.date, item]))
  const today = new Date()
  today.setHours(0, 0, 0, 0)

  const start = new Date(today)
  start.setDate(start.getDate() - 364)
  start.setDate(start.getDate() - start.getDay())

  const formatter = new Intl.DateTimeFormat(locale.value, { month: 'short' })
  const result: WeekColumn[] = []
  const cursor = new Date(start)
  let lastMonth = -1
  while (cursor <= today) {
    const days: DayCell[] = []
    for (let offset = 0; offset < 7; offset += 1) {
      const day = new Date(cursor)
      day.setDate(cursor.getDate() + offset)
      const key = dateKey(day)
      const item = map.get(key)
      days.push({
        key,
        count: item?.submissions ?? 0,
        accepted: item?.accepted ?? 0,
        future: day.getTime() > today.getTime(),
      })
    }
    const month = cursor.getMonth()
    result.push({
      key: dateKey(cursor),
      days,
      monthLabel: month !== lastMonth ? formatter.format(cursor) : '',
    })
    lastMonth = month
    cursor.setDate(cursor.getDate() + 7)
  }
  return result
})

const blocks = computed<WeekBlock[]>(() => {
  const half = Math.ceil(weeks.value.length / 2)
  const chunks = [weeks.value.slice(0, half), weeks.value.slice(half)].filter(
    (chunk) => chunk.length,
  )
  return chunks.map((chunk, blockIndex) => ({
    key: `block-${blockIndex}`,
    weeks: chunk,
    marks: chunk
      .map((week, index) => ({ key: week.key, index, label: week.monthLabel }))
      .filter((mark) => mark.label),
  }))
})

function level(count: number): number {
  if (count <= 0) return 0
  if (count <= 2) return 1
  if (count <= 5) return 2
  if (count <= 9) return 3
  return 4
}

function tooltip(cell: DayCell): string {
  return t('userStats.tooltip', { date: cell.key, count: cell.count, accepted: cell.accepted })
}
</script>

<template>
  <div class="w-full space-y-3">
    <div v-for="block in blocks" :key="block.key">
      <div class="relative mb-1 h-3">
        <span
          v-for="mark in block.marks"
          :key="mark.key"
          class="absolute top-0 text-[10px] leading-3 text-muted-foreground"
          :style="{ left: `${(mark.index / block.weeks.length) * 100}%` }"
        >
          {{ mark.label }}
        </span>
      </div>
      <div class="flex gap-[3px]">
        <div
          v-for="week in block.weeks"
          :key="week.key"
          class="flex min-w-0 flex-1 flex-col gap-[3px]"
        >
          <TooltipHint v-for="cell in week.days" :key="cell.key" :text="cell.future ? '' : tooltip(cell)">
            <span
              class="aspect-square w-full rounded-[2px]"
              :class="cell.future ? 'bg-transparent' : LEVEL_CLASS[level(cell.count)]"
              :aria-label="cell.future ? undefined : tooltip(cell)"
            />
          </TooltipHint>
        </div>
      </div>
    </div>

    <div class="flex items-center justify-end gap-1 text-[10px] text-muted-foreground">
      <span>{{ t('userStats.less') }}</span>
      <span
        v-for="item in [0, 1, 2, 3, 4]"
        :key="item"
        class="size-2.5 rounded-[2px]"
        :class="LEVEL_CLASS[item]"
      />
      <span>{{ t('userStats.more') }}</span>
    </div>
  </div>
</template>