<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, ref, watch, onUnmounted } from 'vue'
import { postPath, profileSolutionPath } from '@/router/contextNavigation'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { CheckCheck } from '@lucide/vue'
import SystemNoticeRow from './SystemNoticeRow.vue'
import { inbox, type Notice, type SystemNotice } from '@/api/inbox'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import LineList from '@/components/common/LineList.vue'
import { Button } from '@/components/ui/button'
import { formatDateTime } from '@/utils/format'
import { failure, poll, refreshCounts } from './poll'
const props = defineProps<{ system: boolean }>()
const { t } = useI18n()
const route = useRoute(),
  router = useRouter()
const items = ref<(Notice | SystemNotice)[]>([]),
  total = ref(0),
  loading = ref(true)
const page = computed(() => Math.max(1, Number(route.query.page) || 1))
const unread = computed(() => route.query.unread === '1')
function filter(p: number, only = unread.value) {
  void router.push({
    path: '/inbox',
    query: {
      tab: props.system ? 'system' : undefined,
      page: p > 1 ? p : undefined,
      unread: only ? '1' : undefined,
    },
  })
}
let seq = 0
let active = true
onUnmounted(() => {
  active = false
  seq++
})
async function load() {
  const id = ++seq
  try {
    const result = await (props.system ? inbox.system : inbox.notices)(page.value, unread.value)
    if (id !== seq) return
    items.value = result.items
    total.value = result.total
    if (!result.items.length && page.value > 1) filter(Math.max(1, Math.ceil(result.total / 20)))
  } catch (e) {
    failure(e)
  } finally {
    if (id === seq) loading.value = false
  }
}
watch([page, unread], () => {
  loading.value = true
  void load()
})
poll(load, 15000)
async function open(item?: Notice | SystemNotice) {
  try {
    if (!item?.read_at) {
      await (props.system ? inbox.readSystem : inbox.read)(item?.id)
      void refreshCounts()
    }
    if (!active) return
    if (item && 'comment_id' in item && item.comment_id && item.target_id) {
      const path = item.problem_id
        ? profileSolutionPath(route, item.problem_id, item.target_id)
        : postPath(route, item.target_id)
      await router.push({ path, query: { comment: item.comment_id } })
    } else await load()
  } catch (e) {
    failure(e)
  }
}
</script>
<template>
  <div class="flex items-center justify-between border-b pb-3 text-sm">
    <label class="flex items-center gap-2"
      ><input type="checkbox" :checked="unread" @change="filter(1, !unread)" />{{
        t('inbox.unread')
      }}</label
    >
    <div class="flex items-center gap-1">
      <Button variant="ghost" size="sm" @click="open()"
        ><CheckCheck class="size-4" />{{ t('inbox.read') }}</Button
      >
    </div>
  </div>
  <LineList
    :items="items"
    :loading="loading"
    :total="total"
    :page="page"
    :show-pager="total > 20"
    :show-size-picker="false"
    :empty-text="t(system ? 'inbox.systemEmpty' : 'inbox.empty')"
    :get-key="(n) => n.id"
    @update:page="filter"
  >
    <template #item="{ item: n }">
      <SystemNoticeRow v-if="system" :notice="n" @read="open(n)" />
      <div v-else class="flex gap-3 py-4 text-sm">
        <UserProfileLink :user-id="n.author?.id" :nickname="n.author?.nickname" class="self-start">
          <BaseAvatar :src="n.author?.avatar_url" :name="n.author?.nickname" :size="36" />
        </UserProfileLink>
        <div class="min-w-0 flex-1">
          <div class="flex flex-wrap items-center gap-2">
            <UserProfileLink
              v-if="n.author"
              :user-id="n.author.id"
              :nickname="n.author.nickname"
              class="font-semibold"
            />
            <span>{{
              n.comment_id
                ? t(`inbox.${n.kind}`)
                : t(n.deleted ? 'inbox.deleted' : 'inbox.unavailable')
            }}</span>
            <time class="ml-auto text-xs text-muted-foreground">{{
              formatDateTime(n.created_at)
            }}</time>
          </div>
          <button
            v-if="n.comment_id || !n.read_at"
            type="button"
            class="mt-1.5 block w-full rounded text-left hover:text-primary"
            @click="open(n)"
          >
            <OverflowText class="line-clamp-2 break-words" :text="n.content || (!n.read_at ? t('inbox.mark') : '')" :lines="2" :focusable="false" />
            <OverflowText v-if="n.title" class="mt-1 block truncate text-xs text-muted-foreground" :text="n.title" :focusable="false" />
          </button>
        </div>
        <span
          v-if="!n.read_at"
          class="mt-1.5 size-2 rounded-full bg-primary"
          :aria-label="t('inbox.new')"
        />
      </div>
    </template>
  </LineList>
</template>
