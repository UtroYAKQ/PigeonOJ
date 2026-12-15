<script setup lang="ts">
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
        <span class="min-w-0 flex-1 truncate text-[12.5px] font-medium">
          {{ share.author.nickname }}
        </span>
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
        :title="share.title"
        class="min-w-0 truncate text-[14px] font-semibold leading-5"
      >
        {{ share.title }}
      </h3>
      <p class="mt-1 line-clamp-1 min-h-5 text-[12.5px] leading-5 text-muted-foreground">
        {{ share.description_excerpt || t('plaza.noExcerpt') }}
      </p>
    </div>

    <div
      class="mt-auto flex items-center justify-end border-t border-border pt-2.5 text-[11px] tabular-nums text-muted-foreground"
    >
      <span class="truncate">
        {{ t('common.updatedAtValue', { time: formatDate(share.updated_at) }) }}
      </span>
    </div>
  </EntityCard>
</template>