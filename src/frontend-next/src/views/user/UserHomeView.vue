<script setup lang="ts">
/**
 * 个人主页（/user）：资料概览 + 设置入口 + 参加过的比赛（网格 / 名称筛选）。
 * 个人资料 / 安全设置 / 会话管理收敛为设置子页，从这里的按钮进入。
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Lock, Monitor, UserRound } from '@lucide/vue'

import { listMyContests } from '@/api/contests'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import PageShell from '@/components/common/PageShell.vue'
import PaginatedCardGrid from '@/components/common/PaginatedCardGrid.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import ContestCard from '@/components/contests/ContestCard.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { usePagination } from '@/composables/usePagination'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { ContestSummary, MyContestItem } from '@/types'

type ContestWithTeam = ContestSummary & { team_id?: string | null }

const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const user = computed(() => userStore.user)

const loading = ref(false)
const rows = ref<MyContestItem[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

const keyword = ref('')

const role = computed(() => {
  const roles = user.value?.roles ?? []
  if (roles.includes('admin')) return 'admin'
  if (roles.includes('user')) return 'user'
  return null
})

const statusTone = computed(() => {
  const status = user.value?.status
  if (status === 'active') return 'success'
  if (status === 'frozen') return 'warning'
  return 'danger'
})

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await listMyContests({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
    })
    if (!isCurrent(seq)) return
    rows.value = result.items
    total.value = result.total
  } catch (error) {
    if (!isCurrent(seq)) return
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

function onSearch(): void {
  resetPage()
  void load()
}

function onPageChange(value: number): void {
  if (value === page.value) return
  changePage(value)
  void load()
}

function onPageSizeChange(value: number): void {
  changeSize(value)
  void load()
}

/** 团队赛回到团队上下文，公开赛走比赛中心上下文 */
function openContest(item: ContestWithTeam): void {
  const teamId = item.team_id
  const path =
    item.contest_type === 'team' && teamId
      ? `/teams/${teamId}/contests/${item.id}`
      : `/contests/${item.id}`
  void router.push(path)
}

function go(path: string): void {
  void router.push(path)
}

onMounted(load)
</script>

<template>
  <PageShell :title="t('user.home')">
    <Card v-if="user" class="p-5">
      <div class="flex flex-col gap-5 lg:flex-row lg:items-start">
        <BaseAvatar
          :src="user.avatar_url"
          :name="user.nickname"
          :size="96"
          class="shrink-0 self-start"
        />

        <div class="min-w-0 flex-1">
          <div class="flex flex-wrap items-center gap-2">
            <h2 class="truncate text-lg font-semibold leading-tight">{{ user.nickname }}</h2>
            <ToneBadge v-if="role" tone="info" :label="t(`user.role.${role}`)" />
            <ToneBadge
              :tone="statusTone"
              :label="t(`user.status.${user.status}`)"
            />
          </div>
          <p class="mt-1.5 text-[13px] leading-5 text-muted-foreground">
            {{ user.signature || t('userHome.noSignature') }}
          </p>

          <dl class="mt-4 grid gap-x-8 gap-y-2.5 text-[12.5px] sm:grid-cols-2">
            <div class="flex min-w-0 items-center gap-2">
              <dt class="shrink-0 text-muted-foreground">{{ t('userHome.email') }}</dt>
              <dd class="flex min-w-0 items-center gap-1.5">
                <span class="truncate">{{ user.email }}</span>
                <ToneBadge
                  :tone="user.email_verified ? 'success' : 'warning'"
                  :label="user.email_verified ? t('profile.verified') : t('profile.unverified')"
                />
              </dd>
            </div>
            <div class="flex min-w-0 items-center gap-2">
              <dt class="shrink-0 text-muted-foreground">{{ t('userHome.createdAt') }}</dt>
              <dd class="truncate tabular-nums">{{ formatDateTime(user.created_at) }}</dd>
            </div>
            <div class="flex min-w-0 items-center gap-2">
              <dt class="shrink-0 text-muted-foreground">{{ t('userHome.lastLoginAt') }}</dt>
              <dd class="truncate tabular-nums">
                {{ user.last_login_at ? formatDateTime(user.last_login_at) : t('userHome.never') }}
              </dd>
            </div>
            <div class="flex min-w-0 items-center gap-2">
              <dt class="shrink-0 text-muted-foreground">{{ t('userHome.contests') }}</dt>
              <dd class="truncate tabular-nums">
                {{ t('userHome.contestCount', { count: total }) }}
              </dd>
            </div>
          </dl>
        </div>

        <div class="flex flex-wrap gap-2 lg:w-[164px] lg:shrink-0 lg:flex-col">
          <Button variant="outline" size="sm" class="justify-start gap-2" @click="go('/user/profile')">
            <UserRound class="size-4" />
            {{ t('user.profile') }}
          </Button>
          <Button variant="outline" size="sm" class="justify-start gap-2" @click="go('/user/security')">
            <Lock class="size-4" />
            {{ t('user.security') }}
          </Button>
          <Button variant="outline" size="sm" class="justify-start gap-2" @click="go('/user/sessions')">
            <Monitor class="size-4" />
            {{ t('user.sessions') }}
          </Button>
        </div>
      </div>
    </Card>

    <section class="mt-5 flex flex-col gap-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-[15px] font-semibold">{{ t('userHome.contests') }}</h2>
        <div class="w-full sm:w-[320px]">
          <SearchFilterBar
            :keyword="keyword"
            :placeholder="t('userHome.searchContest')"
            search-width="200px"
            @update:keyword="keyword = $event"
            @search="onSearch"
            @reset="onSearch"
          />
        </div>
      </div>

      <PaginatedCardGrid
        :items="rows"
        :loading="loading"
        :total="total"
        :page="page"
        :page-size="pageSize"
        :page-sizes="[20, 40, 80]"
        show-size-picker
        :empty-text="t('userHome.contestsEmpty')"
        @update:page="onPageChange"
        @update:page-size="onPageSizeChange"
      >
        <template #default="{ item }">
          <ContestCard :contest="item" @open="openContest" />
        </template>
        <template #pager-left>
          <span class="tabular-nums">{{ t('userHome.contestsTotal', { count: total }) }}</span>
        </template>
      </PaginatedCardGrid>
    </section>
  </PageShell>
</template>