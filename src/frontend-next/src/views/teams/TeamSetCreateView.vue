<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, onMounted, reactive, ref, useId } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2, Plus, RefreshCw, Trash2 } from '@lucide/vue'

import {
  createTeamProblemSet,
  replaceTeamProblemSetItems,
  searchTeamArrangeableProblems,
} from '@/api/teams'
import {
  createOrgProblemSet,
  replaceOrgProblemSetItems,
  searchOrgArrangeableProblems,
} from '@/api/orgProblemSets'
import ErrorState from '@/components/common/ErrorState.vue'
import LineList from '@/components/common/LineList.vue'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'

import ProblemPicker from '@/components/problemsets/ProblemPicker.vue'
import { Button } from '@/components/ui/button'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { message } from '@/utils/feedback'
import { trimMarkdownSource } from '@/utils/markdownSource'
import type { PageResult, ProblemSummary } from '@/types'
import { getOrg } from '@/api/orgs'
import { ApiError } from '@/api/http'
import { useUserStore } from '@/stores/user'
import type { OrgDetail } from '@/types'
import { useTeamAdminGate } from './useTeamAdminGate'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const formId = useId()

const teamId = computed(() => (route.params.teamId ? String(route.params.teamId) : ''))
const orgId = computed(() => (route.params.orgId ? String(route.params.orgId) : null))
const teamGate = useTeamAdminGate(teamId.value)
const user = useUserStore()
const org = ref<OrgDetail | null>(null)
const orgLoading = ref(Boolean(orgId.value))
const orgFailed = ref(false)
const orgForbidden = ref(false)
const allowed = computed(() => orgId.value
  ? Boolean(org.value && (user.isAdmin || org.value.my_role === 'admin'))
  : teamGate.allowed.value)
const gateLoading = computed(() => orgId.value ? orgLoading.value : teamGate.loading.value)
const failed = computed(() => orgId.value ? orgFailed.value : teamGate.failed.value)
const forbidden = computed(() => orgId.value ? orgForbidden.value : teamGate.forbidden.value)
const active = computed(() => orgId.value ? org.value?.status === 'active' : teamGate.team.value?.status === 'active')
async function reloadGate(): Promise<void> {
  if (!orgId.value) { await teamGate.load(); return }
  orgLoading.value = true
  try {
    org.value = await getOrg(orgId.value)
    orgFailed.value = false
    orgForbidden.value = false
  } catch (error) {
    org.value = null
    orgFailed.value = true
    orgForbidden.value = error instanceof ApiError && error.code === 2003
  } finally {
    orgLoading.value = false
  }
}
onMounted(() => { if (orgId.value) void reloadGate() })

const submitting = ref(false)
const form = reactive({ title: '', description: '' })
const chosen = ref<ProblemSummary[]>([])
const pickerOpen = ref(false)
const chosenIds = computed(() => new Set(chosen.value.map((item) => item.id)))

function addProblem(problem: ProblemSummary): void {
  if (chosen.value.some((item) => item.id === problem.id)) return
  chosen.value.push(problem)
}

function removeProblem(index: number): void {
  chosen.value.splice(index, 1)
}

function pickerLoader(query: {
  page: number
  page_size: number
  keyword?: string
  mine?: boolean
  org_only?: boolean
}): Promise<PageResult<ProblemSummary>> {
  if (orgId.value) {
    return searchOrgArrangeableProblems(orgId.value, {
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword,
    }) as Promise<PageResult<ProblemSummary>>
  }
  return searchTeamArrangeableProblems(teamId.value, {
    page: query.page,
    page_size: query.page_size,
    keyword: query.keyword,
    org_only: query.org_only,
  }) as Promise<PageResult<ProblemSummary>>
}

function backToParent(): void {
  if (orgId.value) {
    void router.replace(`/orgs/${orgId.value}?tab=sets`)
    return
  }
  void router.replace(`/teams/${teamId.value}`)
}

async function submitCreate(): Promise<void> {
  if (submitting.value || gateLoading.value || !allowed.value || failed.value || !active.value) return
  if (!form.title.trim()) {
    message.warning(t('teams.space.setTitleRequired'))
    return
  }
  submitting.value = true
  try {
    const created = orgId.value
      ? await createOrgProblemSet(orgId.value, {
          title: form.title.trim(),
          description: trimMarkdownSource(form.description) || undefined,
        })
      : await createTeamProblemSet(teamId.value, {
          title: form.title.trim(),
          description: trimMarkdownSource(form.description) || undefined,
        })
    if (chosen.value.length) {
      const body = {
        items: chosen.value.map((item, index) => ({
          problem_id: item.id,
          sort_order: index,
        })),
      }
      if (orgId.value) {
        await replaceOrgProblemSetItems(orgId.value, created.id, body)
      } else {
        await replaceTeamProblemSetItems(teamId.value, created.id, body)
      }
    }
    message.success(t('teams.space.setCreated'))
    await router.replace(
      orgId.value
        ? `/orgs/${orgId.value}/sets/${created.id}`
        : `/teams/${teamId.value}`,
    )
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="mx-auto flex min-h-full w-full max-w-[1200px] 2xl:max-w-[1680px] flex-col px-4 pb-12 pt-4 sm:px-6">
    <header class="flex flex-wrap items-end justify-between gap-3">
      <div class="min-w-0">
        <h1 class="text-xl font-semibold leading-tight tracking-tight">
          {{ orgId ? t('orgs.sets.create') : t('teams.space.createSet') }}
        </h1>
        <p class="mt-2 text-sm leading-5 text-muted-foreground">
          {{ orgId ? t('orgs.sets.basicHint') : t('teams.space.setBasicHint') }}
        </p>
      </div>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <Button type="button" variant="outline" :disabled="submitting" @click="backToParent">
          {{ t('action.cancel') }}
        </Button>
        <Skeleton v-if="gateLoading" aria-hidden="true" class="h-9 w-14" />
        <Button v-else-if="allowed && !failed" type="submit" :form="formId" :disabled="submitting || !active" :aria-busy="submitting">
          <PageActionLabel :loading="submitting">{{ t('action.save') }}</PageActionLabel>
        </Button>
      </div>
    </header>

    <div class="my-5 h-px bg-border" role="separator" />

    <div v-if="gateLoading" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <Card v-else-if="!allowed || failed" class="list-empty">
      <ErrorState :message="forbidden ? t('teams.detail.forbidden') : t('teams.detail.loadFailed')">
        <template #actions>
          <Button v-if="failed" variant="outline" size="sm" @click="reloadGate">
            <RefreshCw class="size-3.5" />
            {{ t('action.refresh') }}
          </Button>
        </template>
      </ErrorState>
    </Card>

    <form v-else :id="formId" class="space-y-8" @submit.prevent="submitCreate">
      <section>
        <h2 class="text-lg font-medium">{{ t('problemSets.form.basicTitle') }}</h2>
        <p class="mt-1 text-sm leading-5 text-muted-foreground">
          {{ orgId ? t('orgs.sets.basicHint') : t('teams.space.setBasicHint') }}
        </p>
        <div class="my-5 h-px bg-border" role="separator" />

        <div class="space-y-8">
          <div class="grid gap-2">
            <div class="flex items-center justify-between">
              <Label for="team-set-title" class="text-sm font-medium">
                {{ t('problemSets.list.titleLabel') }}
                <span class="text-destructive">*</span>
              </Label>
              <span class="text-[11px] tabular-nums text-muted-foreground">
                {{ form.title.length }}/128
              </span>
            </div>
            <Input
              id="team-set-title"
              v-model="form.title"
              :maxlength="128"
              :placeholder="t('teams.space.setTitleRequired')"
              class="h-10 text-sm"
            />
            <p class="text-[13px] leading-5 text-muted-foreground">
              {{ orgId ? t('orgs.sets.titleHint') : t('teams.space.setTitleHint') }}
            </p>
          </div>

          <div class="grid gap-2">
            <div class="flex items-center justify-between gap-2">
              <Label class="text-sm font-medium">{{ t('problemSets.detail.problems') }}</Label>
              <Button type="button" variant="outline" @click="pickerOpen = true">
                <Plus class="size-4" />
                {{ t('problemSets.form.pickAdd') }}
              </Button>
            </div>
            <LineList
              :items="chosen"
              :empty-text="t('problemSets.detail.empty')"
              :get-key="(item: ProblemSummary) => item.id"
            >
              <template #item="{ item, index }">
                <div class="flex items-center gap-2 py-2">
                  <OverflowText class="min-w-0 flex-1 truncate text-sm" :text="item.title" />
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-xs"
                    class="text-muted-foreground hover:text-destructive"
                    :aria-label="t('problemSets.detail.remove')"
                    @click="removeProblem(index)"
                  >
                    <Trash2 class="size-3.5" />
                  </Button>
                </div>
              </template>
            </LineList>
            <p class="text-[13px] leading-5 text-muted-foreground">
              {{ orgId ? t('orgs.sets.problemsHint') : t('teams.space.setProblemsHint') }}
            </p>
          </div>
        </div>

        </section>

        <section>
          <div class="h-px bg-border" role="separator" />
          <h2 class="pt-8 text-lg font-medium">{{ t('problemSets.list.descLabel') }}</h2>
          <p class="mt-1 text-sm leading-5 text-muted-foreground">
            {{ orgId ? t('orgs.sets.descHint') : t('teams.space.setDescHint') }}
          </p>
          <div class="my-5 h-px bg-border" role="separator" />
          <MarkdownEditor
            v-model="form.description"
            min-height="320px"
            :placeholder="t('problemSets.form.descPlaceholder')"
          />
        </section>
      </form>

      <ProblemPicker
        v-model:show="pickerOpen"
        :chosen-ids="chosenIds"
        :loader="pickerLoader"
        :organization-filter="!orgId && !!teamGate.team.value?.org_id"
        @add="addProblem"
      />
  </div>
</template>
