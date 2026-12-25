<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { LetterPreview, Person } from '@/api/inbox'
import { letterPreviewText } from './letterPreview'

const props = defineProps<{ letter: LetterPreview; peer: Person }>()
const { t } = useI18n()
const author = computed(() =>
  props.letter.sender_id === props.peer.id ? props.peer.nickname : t('inbox.replySelf'),
)
const summary = computed(() =>
  letterPreviewText(props.letter, t('inbox.imagePreview'), t('inbox.removed')),
)
</script>

<template>
  <div
    class="min-w-0 border-l-2 border-current/40 pl-2.5 text-xs leading-snug"
    data-testid="letter-quote"
  >
    <div class="truncate font-medium">{{ author }}</div>
    <p class="line-clamp-2 opacity-80 [overflow-wrap:anywhere]">{{ summary }}</p>
  </div>
</template>
