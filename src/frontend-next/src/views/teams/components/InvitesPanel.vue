<script setup lang="ts">
import UserAvatarNameLinks from '@/components/common/UserAvatarNameLinks.vue'
import { computed, h, ref, watch } from 'vue'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import { useI18n } from 'vue-i18n'
import { UserPlus, Loader2 } from '@lucide/vue'

import { listTeamApplications, reviewTeamApplication } from '@/api/teams'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { Button } from '@/components/ui/button'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { TeamApplicationItem } from '@/types'
import InviteLinkDialog from './InviteLinkDialog.vue'

const props = defineProps<{ teamId: string; active?: boolean }>()

const emit = defineEmits<{ 'members-changed': []; 'pending-count': [count: number] }>()

const { t } = useI18n()

const inviteOpen = ref(false)

// ---- 待审申请 ----
const applications = ref<TeamApplicationItem[]>([])
const loading = ref(false)
const loaded = ref(false)
const reviewingId = ref('')
const { page, pageSize, total, changePage, beginLoad, isCurrent } = usePagination()

async function loadApplications(silent = false): Promise<void> {
  const seq = beginLoad()
  if (!silent) loading.value = true
  try {
    const result = await listTeamApplications(props.teamId, {
      page: page.value,
      page_size: pageSize.value,
    })
    if (!isCurrent(seq)) return
    applications.value = result.items
    total.value = result.total
    loaded.value = true
    emit('pending-count', result.total)
    if (result.items.length === 0 && page.value > 1) {
      changePage(Math.max(1, Math.ceil(result.total / pageSize.value)))
      await loadApplications(silent)
    }
  } catch (error) {
    if (!isCurrent(seq)) return
    if (!silent) message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

function onPageChange(value: number): void {
  changePage(value)
  void loadApplications()
}

async function review(row: TeamApplicationItem, approve: boolean): Promise<void> {
  if (reviewingId.value) return
  reviewingId.value = row.id
  try {
    await reviewTeamApplication(props.teamId, row.id, approve)
    message.success(
      t(approve ? 'teams.applications.approveSuccess' : 'teams.applications.rejectSuccess'),
    )
    await loadApplications()
    if (approve) emit('members-changed')
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    reviewingId.value = ''
  }
}

const columns = computed<AppTableColumn<TeamApplicationItem>[]>(() => [
  {
    key: 'applicant',
    title: t('teams.applications.applicant'),
    cell: (row) =>
      h(UserAvatarNameLinks, {
        userId: row.user_id,
        nickname: row.nickname,
        avatarSize: 30,
        nameClass: 'text-[13px] font-medium',
        class: 'py-0.5',
      }),
  },
  {
    key: 'source',
    title: t('teams.applications.source'),
    width: '120px',
    cell: (row) =>
      row.invite_token
        ? h(ToneBadge, { tone: 'info', label: t('teams.applications.viaInvite') })
        : h(ToneBadge, { tone: 'default', label: t('teams.applications.direct') }),
  },
  {
    key: 'applied_at',
    title: t('teams.applications.appliedAt'),
    width: '170px',
    cell: (row) => formatDateTime(row.applied_at),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'ops',
    width: '150px',
    align: 'right',
    cell: (row) => {
      const busy = reviewingId.value === row.id
      return h('div', { class: 'flex items-center justify-end gap-1.5' }, [
        h(
          Button,
          {
            size: 'xs',
            disabled: Boolean(reviewingId.value),
            onClick: () => review(row, true),
          },
          { default: () => t('teams.applications.approve') },
        ),
        h(
          Button,
          {
            size: 'xs',
            variant: 'outline',
            disabled: Boolean(reviewingId.value),
            onClick: () => review(row, false),
          },
          {
            default: () => [
              busy ? h(Loader2, { class: 'size-3 animate-spin' }) : null,
              t('teams.applications.reject'),
            ],
          },
        ),
      ])
    },
  },
])

watch(() => props.active, (active) => {
  if (active && !reviewingId.value) void loadApplications(true)
})
useVisiblePolling(() => props.active === false || reviewingId.value || loading.value
  ? Promise.resolve() : loadApplications(loaded.value), 30_000)
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <section class="flex min-h-0 flex-1 flex-col gap-2">
      <div class="flex shrink-0 items-center justify-between gap-2">
        <h2 class="text-[13.5px] font-semibold">
          {{ t('teams.detail.tabApplications') }}
        </h2>
        <Button size="sm" @click="inviteOpen = true">
          <UserPlus class="size-4" />
          {{ t('teams.detail.inviteMembers') }}
        </Button>
      </div>
      <PaginatedTable
        :columns="columns"
        :data="applications"
        :loading="loading"
        :total="total"
        :page="page"
        :page-size="pageSize"
        :empty-text="t('teams.applications.empty')"
        @update:page="onPageChange"
      >
        <template #pager-left>
          <span class="tabular-nums">{{ t('teams.stats.pending') }} · {{ total }}</span>
        </template>
      </PaginatedTable>
    </section>

    <InviteLinkDialog v-model:open="inviteOpen" :team-id="teamId" />
  </div>
</template>