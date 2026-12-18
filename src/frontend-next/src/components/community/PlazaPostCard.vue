<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { useI18n } from 'vue-i18n'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import EntityCard from '@/components/common/EntityCard.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import { formatDate } from '@/utils/format'
import type { PlazaPostSummary } from '@/types'

defineProps<{ share: PlazaPostSummary }>()

const emit = defineEmits<{ open: [share: PlazaPostSummary] }>()

const { t } = useI18n()
</script>

<template>
  <EntityCard @select="emit('open', share)">
    <div class="flex min-w-0 items-center gap-2">
      <UserProfileLink
        :user-id="share.author.id"
        :nickname="share.author.nickname"
        class="flex min-w-0 flex-1 items-center gap-2 transition-colors hover:text-primary"
      >
        <BaseAvatar
          kind="user"
          :src="share.author.avatar_url"
          :name="share.author.nickname"
          :size="30"
        />
        <OverflowText class="min-w-0 flex-1 truncate text-[12.5px] font-medium" :text="share.author.nickname" :focusable="false" />
      </UserProfileLink>
      <ToneBadge
        v-if="share.status === 'removed'"
        tone="default"
        :label="t('plaza.statusRemoved')"
        class="shrink-0"
      />
    </div>

    <div class="mt-2.5 min-w-0">
      <h3
        class="min-w-0 text-[14px] font-semibold leading-5"
      ><OverflowText :text="share.title" :focusable="false" /></h3>
      <p class="mt-1 min-h-5 text-[12.5px] leading-5 text-muted-foreground"><OverflowText :text="share.description_excerpt || t('plaza.noExcerpt')" :focusable="false" /></p>
    </div>

    <div
      class="mt-auto flex items-center justify-end border-t border-border pt-2.5 text-[11px] tabular-nums text-muted-foreground"
    >
      <OverflowText class="truncate" :text="t('common.updatedAtValue', { time: formatDate(share.updated_at) })" :focusable="false" />
    </div>
  </EntityCard>
</template>