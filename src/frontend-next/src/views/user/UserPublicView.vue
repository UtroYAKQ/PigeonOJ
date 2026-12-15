<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2, MessagesSquare, NotebookPen, Sparkles } from '@lucide/vue'

import { getUserPublicProfile } from '@/api/users'
import EmptyState from '@/components/common/EmptyState.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { UserPublicProfile } from '@/types'
import PublicGalaxyPanel from './components/PublicGalaxyPanel.vue'
import PublicPlazaPanel from './components/PublicPlazaPanel.vue'
import PublicSolutionsPanel from './components/PublicSolutionsPanel.vue'
import UserPublicProfileCard from './components/UserPublicProfileCard.vue'

type TabValue = 'galaxy' | 'solutions' | 'plaza'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const inAdmin = computed(() => route.name === 'admin-user-profile')
const userId = computed(() => String(route.params.id ?? ''))
const profile = ref<UserPublicProfile | null>(null)
const loading = ref(false)
const notFound = ref(false)

function tabFromQuery(raw: unknown): TabValue {
  return raw === 'solutions' || raw === 'plaza' ? raw : 'galaxy'
}

const tab = ref<TabValue>(tabFromQuery(route.query.tab))

async function loadProfile(): Promise<void> {
  if (!userId.value) return
  loading.value = true
  notFound.value = false
  try {
    profile.value = await getUserPublicProfile(userId.value)
  } catch {
    profile.value = null
    notFound.value = true
  } finally {
    loading.value = false
  }
}

function setTab(value: string | number): void {
  const next = tabFromQuery(value)
  tab.value = next
  const query = { ...route.query }
  if (next === 'galaxy') delete query.tab
  else query.tab = next
  void router.replace({ query })
}

watch(
  () => route.query.tab,
  (raw) => {
    const next = tabFromQuery(raw)
    if (next !== tab.value) tab.value = next
  },
)
watch(userId, () => {
  profile.value = null
  void loadProfile()
})

onMounted(loadProfile)
</script>

<template>
  <WorkbenchShell>
    <div
      class="grid min-h-0 flex-1 grid-cols-1 gap-6 lg:grid-cols-[260px_minmax(0,1fr)]"
    >
      <div
        v-if="loading && !profile"
        class="flex min-h-[50vh] items-center justify-center lg:col-span-2"
      >
        <Loader2 class="size-6 animate-spin text-muted-foreground" />
      </div>
      <div
        v-else-if="notFound"
        class="flex min-h-[50vh] items-center justify-center lg:col-span-2"
      >
        <EmptyState :text="t('userProfile.notFound')" />
      </div>

      <template v-else-if="profile">
        <aside class="min-h-0">
          <UserPublicProfileCard :profile="profile" />
        </aside>

        <section class="flex min-h-0 flex-col gap-4">
          <Tabs
            :model-value="tab"
            class="flex min-h-0 flex-1 flex-col gap-4"
            @update:model-value="setTab"
          >
            <TabsList
              class="user-tabs h-auto w-full flex-nowrap justify-start gap-0.5 overflow-x-auto p-0.5 sm:flex-wrap sm:justify-start sm:gap-1 sm:overflow-visible sm:p-1"
            >
              <TabsTrigger
                value="galaxy"
                class="h-7 flex-none gap-1 px-2 text-[11.5px] sm:h-8 sm:gap-1.5 sm:px-3 sm:text-[12.5px]"
              >
                <Sparkles class="size-3 shrink-0 sm:size-3.5" :stroke-width="1.8" />
                {{ t('user.home') }}
              </TabsTrigger>
              <TabsTrigger
                value="solutions"
                class="h-7 flex-none gap-1 px-2 text-[11.5px] sm:h-8 sm:gap-1.5 sm:px-3 sm:text-[12.5px]"
              >
                <NotebookPen class="size-3 shrink-0 sm:size-3.5" :stroke-width="1.8" />
                {{ t('userProfile.solutions') }}
              </TabsTrigger>
              <TabsTrigger
                value="plaza"
                class="h-7 flex-none gap-1 px-2 text-[11.5px] sm:h-8 sm:gap-1.5 sm:px-3 sm:text-[12.5px]"
              >
                <MessagesSquare class="size-3 shrink-0 sm:size-3.5" :stroke-width="1.8" />
                {{ t('userProfile.plazaPosts') }}
              </TabsTrigger>
            </TabsList>

            <div class="scrollbar-none flex min-h-0 flex-1 flex-col overflow-y-auto pb-1">
              <TabsContent value="galaxy" class="flex flex-col xl:min-h-[480px]">
                <PublicGalaxyPanel :user-id="userId" />
              </TabsContent>
              <TabsContent value="solutions" class="flex min-h-0 flex-col">
                <PublicSolutionsPanel
                  :user-id="userId"
                  :link-base="inAdmin ? '/admin/solutions' : undefined"
                />
              </TabsContent>
              <TabsContent value="plaza" class="flex min-h-0 flex-col">
                <PublicPlazaPanel
                  :user-id="userId"
                  :link-base="inAdmin ? '/admin/plaza' : undefined"
                />
              </TabsContent>
            </div>
          </Tabs>
        </section>
      </template>
    </div>
  </WorkbenchShell>
</template>

<style scoped>
.user-tabs::-webkit-scrollbar {
  display: none;
}
.user-tabs {
  scrollbar-width: none;
}
</style>
