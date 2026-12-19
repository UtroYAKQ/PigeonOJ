<script setup lang="ts">
import { Badge } from '@/components/ui/badge'
import {
  TONE_BADGE_CLASSES,
  type Tone,
} from '@/components/common/tone'

withDefaults(
  defineProps<{
    tone: Tone
    label: string
    // Legacy props are retained for callers; badges no longer render dots.
    dot?: boolean
    pulse?: boolean
  }>(),
  { dot: false, pulse: false },
)
</script>

<template>
  <Badge
    variant="outline"
    class="h-5 border px-2 text-[11.5px] font-medium"
    :class="TONE_BADGE_CLASSES[tone]"
  >
    {{ label }}
  </Badge>
</template>