<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { createOrgProblem, getOrgProblem } from '@/api/orgs'
import { createProblem, getProblem, listActiveTags, updateProblem } from '@/api/problems'

import { languageOptions, choices } from '@/constants/languages'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import type { ProblemLanguage } from '@/types'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'
import { Button } from '@/components/ui/button'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { message } from '@/utils/feedback'
import type {
  ProblemCreatePayload,
  ProblemDetail,
  ProblemEditPayload,
  ProblemTagItem,
} from '@/types'
import CollapsibleEditor from '@/views/problems/components/CollapsibleEditor.vue'
import StatementMetaGrid from '@/views/problems/components/StatementMetaGrid.vue'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const isEdit = computed(() => Boolean(route.params.id ?? route.params.problemId))

const orgId = computed(() => (route.params.orgId ? String(route.params.orgId) : null))
const isOrg = computed(() => orgId.value !== null)

const saving = ref(false)
/** 当前触发的保存动作：把加载指示器挂在被点击的按钮上，而非固定挂在「下一步」 */
const savingAction = ref<'next' | 'exit' | null>(null)
const loading = ref(isEdit.value)
const allowed = ref(!isEdit.value)
const loadedCrumbTitle = ref('')
useNavigationCrumbTitle(() => loadedCrumbTitle.value)
const tagOptions = ref<ProblemTagItem[]>([])
const noteDefaultOpen = ref(false)
const solutionDefaultOpen = ref(false)
let baseline: ProblemEditPayload | null = null

const languageMode = ref<'default' | 'sql' | 'custom'>('default')
const customLanguages = ref<ProblemLanguage[]>(choices())
const form = reactive({
  title: '',
  background: '',
  description: '',
  input_description: '',
  output_description: '',
  note: '',
  solution: '',
  /** 标签名（激活标签；≤8） */
  tags: [] as string[],
  visibility: 'private',
  time_limit_ms: '1000',
  memory_limit_mb: '256',
  /** 难度分（手动填写；空 = 未评分） */
  difficulty: '',
})

const visibilityOptions = computed(() => {
  // 组织题恒 org_visible；其余为全站题 public / private
  if (isOrg.value || form.visibility === 'org_visible') {
    return [{ label: t('problems.visibility.org_visible'), value: 'org_visible' }]
  }
  return [
    { label: t('problems.create.visibilityPublic'), value: 'public' },
    { label: t('problems.create.visibilityPrivate'), value: 'private' },
  ]
})

async function loadTagOptions(): Promise<void> {
  try {
    tagOptions.value = await listActiveTags()
  } catch {
    /* 标签加载失败不阻塞题面编辑 */
  }
}

async function loadExisting(): Promise<void> {
  if (!isEdit.value) return
  loading.value = true
  try {
    const loaded: ProblemDetail = isOrg.value
      ? await getOrgProblem(orgId.value!, String(route.params.problemId))
      : await getProblem(String(route.params.id))
    if (!loaded.can_manage) throw new Error(t('problems.create.noPermission'))
    const scope = loaded.pending_languages ?? loaded.allowed_languages ?? 'default'
    languageMode.value = Array.isArray(scope) ? 'custom' : scope
    customLanguages.value = [...choices(scope)]
    Object.assign(form, {
      title: loaded.title,
      background: loaded.background,
      description: loaded.description,
      input_description: loaded.input_description ?? '',
      output_description: loaded.output_description ?? '',
      note: loaded.note ?? '',
      solution: loaded.solution ?? '',
      // loaded.tags 是 ProblemTagItem[]（含 id/name/color），form.tags 仅保存标签名
      tags: (loaded.tags ?? []).map((tag) => tag.name),
      visibility: loaded.visibility ?? 'public',
      time_limit_ms: String(loaded.time_limit_ms),
      memory_limit_mb: String(loaded.memory_limit_mb),
      difficulty:
        loaded.difficulty === null || loaded.difficulty === undefined
          ? ''
          : String(loaded.difficulty),
    })
    if (form.note) noteDefaultOpen.value = true
    if (form.solution) solutionDefaultOpen.value = true
    baseline = buildPayload()
    loadedCrumbTitle.value = loaded.title
    allowed.value = true
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('problems.detail.loadFailed'))
    void router.push(isOrg.value ? `/orgs/${orgId.value}` : '/admin/problems')
  } finally {
    loading.value = false
  }
}

function validate(): boolean {
  if (languageMode.value === 'custom' && !customLanguages.value.length) {
    message.error(t('problems.create.needLanguage'))
    return false
  }
  if (!form.title.trim() || !form.background.trim() || !form.description.trim()) {
    message.error(t('problems.wizard.needStatement'))
    return false
  }
  if (!form.input_description.trim() || !form.output_description.trim()) {
    message.error(t('problems.create.ioRequired'))
    return false
  }
  return true
}

function parseNumber(raw: string | number, fallback: number, min: number): number {
  const parsed = Number(raw)
  if (!Number.isFinite(parsed)) return fallback
  return Math.max(min, Math.trunc(parsed))
}

function buildPayload(): ProblemEditPayload {
  // number 输入框经 v-model 后可能已是 number，统一转字符串再解析
  const difficultyText = String(form.difficulty ?? '').trim()
  const difficulty = Number(difficultyText)
  return {
    allowed_languages: languageMode.value === 'custom' ? [...customLanguages.value] : languageMode.value,
    title: form.title,
    background: form.background,
    description: form.description,
    input_description: form.input_description || null,
    output_description: form.output_description || null,
    // 空字符串 = 清空说明（后端 PUT 语义："" 置 NULL）
    note: form.note,
    solution: form.solution || null,
    tags: [...form.tags],
    // 组织题 visibility 恒 org_visible，由服务端强制，不可显式提交
    visibility:
      isOrg.value || form.visibility === 'org_visible' ? undefined : form.visibility,
    time_limit_ms: parseNumber(form.time_limit_ms, 1000, 1),
    memory_limit_mb: parseNumber(form.memory_limit_mb, 256, 16),
    difficulty:
      difficultyText === '' || !Number.isFinite(difficulty)
        ? null
        : Math.max(0, Math.trunc(difficulty)),
  }
}

function sameTags(left: string[] = [], right: string[] = []): boolean {
  if (left.length !== right.length) return false
  const normalizedLeft = [...left].sort()
  const normalizedRight = [...right].sort()
  return normalizedLeft.every((tag, index) => tag === normalizedRight[index])
}

function buildEditPatch(current: ProblemEditPayload): ProblemEditPayload {
  if (!baseline) return current
  const patch: ProblemEditPayload = {}
  if (JSON.stringify(current.allowed_languages) !== JSON.stringify(baseline.allowed_languages))
    patch.allowed_languages = current.allowed_languages
  if (current.title !== baseline.title) patch.title = current.title
  if (current.background !== baseline.background) patch.background = current.background
  if (current.description !== baseline.description) patch.description = current.description
  if (current.input_description !== baseline.input_description)
    patch.input_description = current.input_description
  if (current.output_description !== baseline.output_description)
    patch.output_description = current.output_description
  if (current.note !== baseline.note) patch.note = current.note
  if (current.solution !== baseline.solution) patch.solution = current.solution ?? ''
  if (!sameTags(current.tags, baseline.tags)) patch.tags = current.tags
  if (current.visibility !== undefined && current.visibility !== baseline.visibility)
    patch.visibility = current.visibility
  if (current.time_limit_ms !== baseline.time_limit_ms) patch.time_limit_ms = current.time_limit_ms
  if (current.memory_limit_mb !== baseline.memory_limit_mb)
    patch.memory_limit_mb = current.memory_limit_mb
  if (current.difficulty !== baseline.difficulty) patch.difficulty = current.difficulty
  return patch
}

/** 持久化题面（新建则先建草稿），成功返回题目 id，失败返回 null */
async function persist(action: 'next' | 'exit'): Promise<string | null> {
  if (!allowed.value || loading.value || saving.value || !validate()) return null
  saving.value = true
  savingAction.value = action
  try {
    const payload = buildPayload()
    if (isEdit.value) {
      const id = String(route.params.id ?? route.params.problemId)
      const patch = buildEditPatch(payload)
      if (Object.keys(patch).length > 0) {
        await updateProblem(id, patch)
        baseline = payload
      }
      message.success(t('problems.create.saved'))
      return id
    }
    const created = isOrg.value
      ? await createOrgProblem(orgId.value!, payload as ProblemCreatePayload)
      : await createProblem(payload as ProblemCreatePayload)
    message.success(t('problems.create.saved'))
    return created.id
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
    return null
  } finally {
    saving.value = false
    savingAction.value = null
  }
}

/** 下一步：持久化题面后进入「样例与测试点」页（团队上下文走团队路由） */
async function goNext(): Promise<void> {
  const id = await persist('next')
  if (!id) return
  const target = isOrg.value
    ? `/orgs/${orgId.value}/problems/${id}/edit/cases`
    : `/admin/problems/${id}/edit/cases`
  // 新建用 replace：浏览器后退不会回到 /new 造成重复建草稿
  await (isEdit.value ? router.push(target) : router.replace(target))
}

/** 保存并退出：持久化题面后返回来源列表 */
async function saveAndExit(): Promise<void> {
  if (!(await persist('exit'))) return
  await router.push(isOrg.value ? `/orgs/${orgId.value}` : '/admin/problems')
}

onMounted(() => {
  if (isOrg.value && !isEdit.value) form.visibility = 'org_visible'
  void loadTagOptions()
  void loadExisting()
})
</script>

<template>
  <div class="mx-auto flex min-h-full w-full max-w-[1200px] 2xl:max-w-[1680px] flex-col px-4 pb-12 pt-4 sm:px-6">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <div class="flex min-w-0 flex-wrap items-center gap-2">
        <h1 class="text-xl font-semibold leading-tight tracking-tight">
          {{ isEdit ? t('problems.create.editTitle') : t('problems.create.title') }}
        </h1>
      </div>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <div v-if="loading" aria-hidden="true" class="h-9 w-44 animate-pulse rounded-md bg-muted" />
        <template v-else-if="allowed">
          <Button type="button" variant="outline" :disabled="saving || loading" :aria-busy="savingAction === 'exit'" @click="saveAndExit">
            <PageActionLabel :loading="savingAction === 'exit'">
              {{ t('problems.wizard.saveExit') }}
            </PageActionLabel>
          </Button>
          <Button type="button" :disabled="saving || loading" :aria-busy="savingAction === 'next'" @click="goNext">
            <PageActionLabel :loading="savingAction === 'next'">
              {{ t('problems.wizard.next') }}
            </PageActionLabel>
          </Button>
        </template>
      </div>
    </header>

    <div class="my-5 h-px bg-border" role="separator" />

    <div v-if="loading" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <form v-else-if="allowed" class="space-y-8" @submit.prevent="goNext">
      <section>
        <h2 class="text-lg font-medium">{{ t('problems.create.sectionBasic') }}</h2>
        <p class="mt-1 text-sm leading-5 text-muted-foreground">
          {{ t('problems.create.sectionBasicHint') }}
        </p>
        <div class="my-5 h-px bg-border" role="separator" />

        <div class="space-y-8">
          <div class="grid max-w-[520px] gap-2">
            <Label class="text-sm font-medium">
              {{ t('problems.create.name') }}
              <span class="text-destructive">*</span>
            </Label>
            <Input
              id="problem-title"
              v-model="form.title"
              class="h-10 text-sm"
              :aria-label="t('problems.create.name')"
            />
            <p class="text-[13px] leading-5 text-muted-foreground">
              {{ t('problems.create.titleHint') }}
            </p>
          </div>

          <div class="grid gap-2">
            <Label for="problem-languages">{{ t('problems.create.languages') }}</Label>
            <Select v-model="languageMode">
              <SelectTrigger id="problem-languages" class="h-10 w-full max-w-[360px]"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="default">{{ t('problems.create.regular') }}</SelectItem>
                <SelectItem value="sql">SQL · SQLite</SelectItem>
                <SelectItem value="custom">{{ t('problems.create.customLanguages') }}</SelectItem>
              </SelectContent>
            </Select>
            <div v-if="languageMode === 'custom'" class="flex flex-wrap gap-4 py-1">
              <label v-for="item in languageOptions" :key="item.value" class="flex items-center gap-2 text-sm">
                <input v-model="customLanguages" type="checkbox" class="accent-primary" :value="item.value" />
                {{ item.label }}
              </label>
            </div>
          </div>

          <StatementMetaGrid
            v-model:tags="form.tags"
            v-model:visibility="form.visibility"
            v-model:time-limit="form.time_limit_ms"
            v-model:memory-limit="form.memory_limit_mb"
            v-model:difficulty="form.difficulty"
            :visibility-options="visibilityOptions"
            :show-visibility="!isOrg && form.visibility !== 'org_visible'"
            :tag-options="tagOptions"
          />
        </div>
      </section>

      <section>
        <div class="h-px bg-border" role="separator" />
        <h2 class="pt-8 text-lg font-medium">{{ t('problems.create.sectionStatement') }}</h2>
        <p class="mt-1 text-sm leading-5 text-muted-foreground">
          {{ t('problems.create.sectionStatementHint') }}
        </p>
        <div class="my-5 h-px bg-border" role="separator" />

        <div class="space-y-8">
          <div class="grid gap-2">
            <Label class="text-sm font-medium">
              {{ t('problems.create.background') }}
              <span class="text-destructive">*</span>
            </Label>
            <MarkdownEditor v-model="form.background" fixed-height="220px" compact enable-html />
          </div>

          <div class="grid gap-2">
            <Label class="text-sm font-medium">
              {{ t('problems.create.statement') }}
              <span class="text-destructive">*</span>
            </Label>
            <MarkdownEditor v-model="form.description" fixed-height="420px" enable-html />
          </div>

          <div class="grid gap-6 lg:grid-cols-2">
            <div class="grid gap-2">
              <Label class="text-sm font-medium">
                {{ t('problems.create.inputDescription') }}
                <span class="text-destructive">*</span>
              </Label>
              <MarkdownEditor v-model="form.input_description" fixed-height="220px" compact enable-html />
            </div>
            <div class="grid gap-2">
              <Label class="text-sm font-medium">
                {{ t('problems.create.outputDescription') }}
                <span class="text-destructive">*</span>
              </Label>
              <MarkdownEditor v-model="form.output_description" fixed-height="220px" compact enable-html />
            </div>
          </div>

          <div class="space-y-3">
            <CollapsibleEditor
              v-model="form.note"
              :title="t('problems.create.note')"
              :add-label="t('problems.create.noteAdd')"
              :hide-label="t('problems.create.noteHide')"
              :default-open="noteDefaultOpen"
              fixed-height="200px"
              compact
              enable-html

            />
            <CollapsibleEditor
              v-model="form.solution"
              :title="t('problems.create.solution')"
              :add-label="t('problems.create.solutionAdd')"
              :hide-label="t('problems.create.solutionHide')"
              :default-open="solutionDefaultOpen"
              fixed-height="260px"
              enable-html
            />
          </div>
        </div>
      </section>
    </form>
  </div>
</template>
