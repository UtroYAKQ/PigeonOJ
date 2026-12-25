<script setup lang="ts">
import { TooltipHint } from '@/components/ui/tooltip'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useEventListener, useResizeObserver } from '@vueuse/core'
import { BookOpen, ChevronDown, History, Loader2, Play, Send, Settings } from '@lucide/vue'

import { addBookmark, getBookmarkStatus, removeBookmark } from '@/api/problems'
import CodeEditor from '@/components/common/CodeEditor.vue'
import SplitPane from '@/components/common/SplitPane.vue'
import LanguageSelect from '@/components/common/LanguageSelect.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import EditorSettingsDialog from '@/components/problem/EditorSettingsDialog.vue'
import ProblemMetaBar from '@/components/problem/ProblemMetaBar.vue'
import ProblemStatement from '@/components/problem/ProblemStatement.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  clearEditorPreview,
  setEditorPreview,
  setEditorTheme,
  useEditorPreferences,
} from '@/composables/useEditorPreferences'
import {
  DEFAULT_EDITOR_FONT_FAMILY,
  DEFAULT_EDITOR_FONT_SIZE,
  clampEditorFontSize,
  type EditorPreferences,
} from '@/editor/editorPreferences'
import { isEditorThemeValue } from '@/editor/editorThemeOptions'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'

import type { ProblemWorkbenchProblem, ProblemLanguage, SelfTestResult } from '@/types'

const props = withDefaults(
  defineProps<{
    problem: ProblemWorkbenchProblem
    stacked?: boolean
    submitting?: boolean
    submitDisabled?: boolean
    showSolution?: boolean
    hidePublishedStatus?: boolean
    showVisibility?: boolean
    selfTesting?: boolean
    selfTestResult?: SelfTestResult | null
    solutionsHref?: string
    /** 比赛进行中：隐藏收藏错题本入口 */
    bookmarkDisabled?: boolean
  }>(),
  { showSolution: true, selfTestResult: null, bookmarkDisabled: false },
)

const emit = defineEmits<{
  submit: []
  'show-submissions': []
  'self-test': []
}>()

const code = defineModel<string>('code', { required: true })
const language = defineModel<ProblemLanguage>('language', { required: true })
const selfTestInput = defineModel<string>('self-test-input', { default: '' })
const seededInput = ref(false)
watch(language, (value) => {
  if (value === 'sqlite' && !seededInput.value) {
    if (!selfTestInput.value) selfTestInput.value = props.problem.samples[0]?.input ?? ''
    seededInput.value = true
  }
}, { immediate: true })

const { t } = useI18n()
const router = useRouter()
const userStore = useUserStore()
const { editorTheme } = useEditorPreferences()

const bookmarked = ref(false)
const bookmarking = ref(false)
const bookmarkKnown = ref(false)
const bookmarkContext = computed(() => {
  const problemId = props.problem?.id
  const userId = userStore.user?.id
  if (!userStore.isLoggedIn || !userId || props.bookmarkDisabled || !problemId) return null
  return { problemId, userId }
})
type BookmarkContext = NonNullable<typeof bookmarkContext.value>
let bookmarkSequence = 0

function isCurrentBookmark(context: BookmarkContext, sequence: number): boolean {
  const current = bookmarkContext.value
  return (
    sequence === bookmarkSequence && current?.problemId === context.problemId &&
    current.userId === context.userId
  )
}

async function loadBookmark(context: BookmarkContext, sequence: number): Promise<void> {
  if (!isCurrentBookmark(context, sequence)) return
  bookmarking.value = true
  try {
    const result = await getBookmarkStatus(context.problemId)
    if (!isCurrentBookmark(context, sequence)) return
    bookmarked.value = result.bookmarked
    bookmarkKnown.value = true
  } catch {
    if (isCurrentBookmark(context, sequence)) bookmarkKnown.value = false
  } finally {
    if (isCurrentBookmark(context, sequence)) bookmarking.value = false
  }
}

async function toggleBookmark(): Promise<void> {
  const context = bookmarkContext.value
  if (!context || bookmarking.value) return
  const sequence = bookmarkSequence
  // 状态查询失败时先重试查询，不能将未知状态当作未收藏并直接写入。
  if (!bookmarkKnown.value) {
    await loadBookmark(context, sequence)
    return
  }
  bookmarking.value = true
  try {
    const result = bookmarked.value
      ? await removeBookmark(context.problemId)
      : await addBookmark(context.problemId)
    if (!isCurrentBookmark(context, sequence)) return
    bookmarked.value = result.bookmarked
    message.success(
      result.bookmarked ? t('problems.detail.bookmarkAdded') : t('problems.detail.bookmarkRemoved'),
    )
  } catch (error) {
    if (isCurrentBookmark(context, sequence))
      message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    if (isCurrentBookmark(context, sequence)) bookmarking.value = false
  }
}

// 书签状态不参与首屏渲染：延后到题面 / 编辑器开始稳定后再请求。
// 赛程开放收藏、切题或切换用户时，即使题目 id 没有变化也须重新查询。
let bookmarkTimer: number | null = null
function scheduleBookmarkLoad(context: BookmarkContext | null): void {
  const sequence = ++bookmarkSequence
  if (bookmarkTimer !== null) window.clearTimeout(bookmarkTimer)
  bookmarkTimer = null
  bookmarked.value = false
  bookmarkKnown.value = false
  bookmarking.value = context !== null
  if (!context) return
  bookmarkTimer = window.setTimeout(() => {
    bookmarkTimer = null
    void loadBookmark(context, sequence)
  }, 400)
}

watch(bookmarkContext, scheduleBookmarkLoad, { immediate: true, flush: 'sync' })

const settingsOpen = ref(false)
const persistedEditorPreferences = computed<EditorPreferences>(() => {
  const user = userStore.user
  const userTheme = user?.editor_theme

  return {
    theme: isEditorThemeValue(userTheme) ? userTheme : editorTheme.value,
    fontFamily: user?.editor_font_family ?? DEFAULT_EDITOR_FONT_FAMILY,
    fontSize: clampEditorFontSize(user?.editor_font_size ?? DEFAULT_EDITOR_FONT_SIZE),
  }
})

const savingEditorPrefs = ref(false)

async function onEditorSettingsSave(preferences: EditorPreferences): Promise<void> {
  savingEditorPrefs.value = true
  try {
    setEditorTheme(preferences.theme)
    await userStore.updateProfile({
      editor_theme: preferences.theme,
      editor_font_family: preferences.fontFamily,
      editor_font_size: preferences.fontSize,
    })
    clearEditorPreview()
    settingsOpen.value = false
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    savingEditorPrefs.value = false
  }
}

function onEditorSettingsPreview(preferences: EditorPreferences): void {
  setEditorPreview(preferences)
}

watch(settingsOpen, (open) => {
  if (!open) clearEditorPreview()
})

onBeforeUnmount(clearEditorPreview)

/**
 * 自测控制台常驻底部：常态只露控制条（自测 / 提交按钮都在这一行），
 * 拖动上方分隔条可自由调整高度。高度按 px 持久化，
 * 下限保证可读；拖拽 / 展开共用同一上限，保证下次展开沿用同一高度。
 */
// 默认展开高度按样例输入可读性调高；下限保留 140px 便于手动压缩
const CONSOLE_HEIGHT_KEY = 'pigeonoj.problems.consoleHeight.v2'
const LEGACY_CONSOLE_HEIGHT_KEY = 'pigeonoj.problems.consoleHeight'
const CONSOLE_HEIGHT_DEFAULT = 520
const CONSOLE_HEIGHT_MIN = 140
const EDITOR_MIN_HEIGHT = 220
/** 允许覆盖编辑器时仍保留少量高度，避免编辑器归零卡死 */
const EDITOR_MIN_HEIGHT_COVER = 64

function loadConsoleHeight(): number {
  for (const key of [CONSOLE_HEIGHT_KEY, LEGACY_CONSOLE_HEIGHT_KEY]) {
    const raw = Number(localStorage.getItem(key))
    if (Number.isFinite(raw) && raw >= CONSOLE_HEIGHT_MIN) return raw
  }
  return CONSOLE_HEIGHT_DEFAULT
}

const consoleCollapsed = ref(true)
const consoleHeight = ref(loadConsoleHeight())
const activeTab = ref<'result' | 'input'>('result')
const rightRef = ref<HTMLElement>()
const toolbarRef = ref<HTMLElement>()
const editorRef = ref<HTMLElement>()
const consoleRef = ref<HTMLElement>()

let resizing = false
let tracking = false
let dragStarted = false

let startY = 0
let startHeight = 0

let resizeFrame: number | undefined
let pendingY = 0
let lastRightHeight = 0

/** 控制台输入区内有焦点时冻结高度：移动端软键盘弹出会改变可视视口，不能再触发任何自动约束 */
const consoleFocused = ref(false)

function onConsoleFocusIn(event: FocusEvent): void {
  const el = event.target as HTMLElement | null
  consoleFocused.value = el?.tagName === 'TEXTAREA' || el?.tagName === 'INPUT'
}

function onConsoleFocusOut(): void {
  requestAnimationFrame(() => {
    const el = document.activeElement as HTMLElement | null
    consoleFocused.value = Boolean(
      el &&
        consoleRef.value?.contains(el) &&
        (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT'),
    )
  })
}

const consoleStyle = computed(() =>
  consoleCollapsed.value ? undefined : { height: `${consoleHeight.value}px` },
)

function clampConsoleHeight(value: number, allowCover = false): number {
  const available = rightRef.value?.clientHeight ?? 0
  // 布局尚未就绪时不做压缩，避免把记忆高度压到最小值
  if (available <= 0) return Math.max(CONSOLE_HEIGHT_MIN, value)
  // 拖拽 / 展开共用同一套上限：允许覆盖编辑器时也保留少量高度，避免编辑器归零卡死。
  // 两者口径必须一致，否则展开时会把拖拽保存的高度压小并覆盖 localStorage
  const editorMin = allowCover ? EDITOR_MIN_HEIGHT_COVER : EDITOR_MIN_HEIGHT
  const reserved = (toolbarRef.value?.offsetHeight ?? 0) + editorMin
  const max = Math.max(CONSOLE_HEIGHT_MIN, Math.floor(available - reserved))
  return Math.min(max, Math.max(CONSOLE_HEIGHT_MIN, value))
}

function persistConsoleHeight(): void {
  try {
    localStorage.setItem(CONSOLE_HEIGHT_KEY, String(consoleHeight.value))
  } catch {
    /* 持久化不可用时仅保留当前会话高度 */
  }
}

function applyResize(): void {
  resizeFrame = undefined
  if (!resizing) return
  consoleHeight.value = clampConsoleHeight(startHeight + startY - pendingY, true)
  consoleCollapsed.value = false
}

/** 展开控制台：沿用上次高度（含手动压缩后的较小值），只按与拖拽一致的上限约束 */
function openConsole(): void {
  consoleHeight.value = clampConsoleHeight(consoleHeight.value, true)
  consoleCollapsed.value = false
}

function toggleConsole(): void {
  if (consoleCollapsed.value) openConsole()
  else consoleCollapsed.value = true
}

/** 把手单击开合：鼠标/触控的单击在 pointerup 里处理，detail=0 才是键盘触发 */
function onHandleClick(event: MouseEvent): void {
  if (event.detail !== 0) return
  toggleConsole()
}

function onHandlePointerDown(event: PointerEvent): void {
  if (event.button !== 0) return
  event.preventDefault()
  tracking = true
  dragStarted = false
  startY = event.clientY
  // 从收起态起拖时以控制条实际高度为基准，展开过程跟手不跳变
  startHeight = consoleRef.value?.getBoundingClientRect().height ?? consoleHeight.value
}

function beginDrag(): void {
  dragStarted = true
  resizing = true
  if (consoleCollapsed.value) {
    consoleCollapsed.value = false
    startHeight = CONSOLE_HEIGHT_MIN
    startY = pendingY
  }
  document.body.classList.add('is-console-resizing')
}

function onResizeMove(event: PointerEvent): void {
  if (!tracking) return
  pendingY = event.clientY
  if (!dragStarted) {
    // 位移超过 3px 才进入拖拽，轻点仍视为开合
    if (Math.abs(pendingY - startY) < 3) return
    beginDrag()
  }
  if (resizeFrame !== undefined) return
  resizeFrame = requestAnimationFrame(applyResize)
}

function onResizeEnd(): void {
  if (!tracking && !resizing) return
  const wasDrag = dragStarted
  tracking = false
  dragStarted = false
  if (resizeFrame !== undefined) {
    cancelAnimationFrame(resizeFrame)
    resizeFrame = undefined
  }
  document.body.classList.remove('is-console-resizing')

  if (!wasDrag) {
    toggleConsole()
    return
  }

  resizing = false
  // 旧 UI 手感：展开态拖得太小视为取消，还原拖前高度并收起
  if (consoleHeight.value <= CONSOLE_HEIGHT_MIN && startHeight > CONSOLE_HEIGHT_MIN) {
    consoleCollapsed.value = true
    consoleHeight.value = startHeight
  } else {
    consoleHeight.value = clampConsoleHeight(consoleHeight.value, true)
  }
  persistConsoleHeight()
}

function onTabClick(value: 'result' | 'input'): void {
  if (!consoleCollapsed.value && activeTab.value === value) {
    consoleCollapsed.value = true
    return
  }
  activeTab.value = value
  openConsole()
}


function onResizeKeydown(event: KeyboardEvent): void {
  const step = event.shiftKey ? 64 : 24
  if (event.key === 'ArrowUp')
    consoleHeight.value = clampConsoleHeight(consoleHeight.value + step, true)
  else if (event.key === 'ArrowDown')
    consoleHeight.value = clampConsoleHeight(consoleHeight.value - step, true)
  else if (event.key === 'Home') consoleHeight.value = clampConsoleHeight(CONSOLE_HEIGHT_DEFAULT)
  else return
  event.preventDefault()
  consoleCollapsed.value = false
  persistConsoleHeight()
}

useEventListener(window, 'pointermove', onResizeMove)
useEventListener(window, 'pointerup', onResizeEnd)
useEventListener(window, 'pointercancel', onResizeEnd)
useEventListener(window, 'blur', onResizeEnd)
// 容器尺寸变化（窗口缩放 / 左右分栏拖动导致工具栏换行）后重新约束高度
let rightHeightReady = false
useResizeObserver(rightRef, () => {
  // 输入区聚焦（移动端键盘弹起）或拖拽中：保持用户当前高度，不做任何自动约束
  if (resizing || consoleFocused.value) return
  const height = rightRef.value?.clientHeight ?? 0
  if (height <= 0) return
  // 首帧只记录基准高度：此时布局未稳定，压缩会覆盖已记忆的高度
  if (!rightHeightReady) {
    rightHeightReady = true
    lastRightHeight = height
    return
  }
  // 右栏变矮（输入法 / 视口收缩）时不回退用户已调好的高度，只在变高时重新约束
  if (height <= lastRightHeight) {
    lastRightHeight = height
    return
  }
  lastRightHeight = height
  consoleHeight.value = clampConsoleHeight(consoleHeight.value, true)
})

// 除拖拽外的所有高度变化（展开、切 tab、自测、窗口自适应）都立即落盘，保证下次打开沿用同一高度
watch(consoleHeight, () => {
  if (resizing) return
  persistConsoleHeight()
})

onBeforeUnmount(() => {
  if (resizeFrame !== undefined) cancelAnimationFrame(resizeFrame)
  ++bookmarkSequence
  if (bookmarkTimer !== null) window.clearTimeout(bookmarkTimer)
  document.body.classList.remove('is-console-resizing')
})

watch(
  () => props.selfTestResult,
  (value) => {
    if (!value) return
    activeTab.value = 'result'
    openConsole()
  },
)

function runSelfTest(): void {
  if (!code.value.trim() || props.selfTesting) return
  activeTab.value = 'result'
  openConsole()
  emit('self-test')
}

/** 样例输入一键填入自测输入框，并切到输入分区 */
function importSampleInput(input: string): void {
  selfTestInput.value = input
  activeTab.value = 'input'
  openConsole()
  message.success(t('problems.detail.sampleImported'))
}
</script>

<template>
  <SplitPane
    storage-key="pigeonoj.problems.split"
    :stacked="stacked"
    hide-left-scrollbar
    snap
    :snap-handle-label="t('problems.detail.splitRestoreHint')"
  >
    <template #left>
      <Card class="overflow-hidden" :class="stacked ? undefined : 'min-h-full'">
        <div class="border-b border-border px-4 py-3.5">
          <ProblemMetaBar
            :problem="problem"
            show-title
            :hide-published-status="hidePublishedStatus"
            :show-visibility="showVisibility"
            :bookmarkable="bookmarkContext !== null"
            :bookmarked="bookmarked"
            :bookmarking="bookmarking"
            @toggle-bookmark="toggleBookmark"
          >
            <template #details><slot name="problem-details" /></template>
          </ProblemMetaBar>
        </div>
        <div class="px-4 py-4">
          <ProblemStatement
            :problem="problem"
            :show-solution="showSolution"
            :sqlite="language === 'sqlite'"
            :allow-import="!$slots['editor-unavailable']"
            @import-input="importSampleInput"
          />
        </div>
      </Card>
    </template>

    <template #right>
      <slot name="editor-unavailable" v-if="$slots['editor-unavailable']" />
      <section
        v-else
        ref="rightRef"
        class="code-surface flex h-[min(70lvh,640px)] min-h-[360px] flex-col min-[900px]:min-h-[420px]"
        :class="stacked ? undefined : 'min-[900px]:h-full'"
      >
        <div
          ref="toolbarRef"
          class="workbench-toolbar flex shrink-0 flex-wrap items-center gap-2 pb-2"
        >
          <LanguageSelect v-model="language" :scope="problem.allowed_languages" />
          <div class="ml-auto flex items-center gap-2">
            <TooltipHint :text="t('problems.detail.settings')">
              <Button
                variant="outline"
                size="sm"
                :aria-label="t('problems.detail.settings')"
                @click="settingsOpen = true"
              >
                <Settings class="size-4" />
                <span class="toolbar-label">{{ t('problems.detail.settings') }}</span>
              </Button>
            </TooltipHint>
            <TooltipHint :text="t('problems.detail.mySubmissions')">
              <Button
                variant="outline"
                size="sm"
                :aria-label="t('problems.detail.mySubmissions')"
                @click="emit('show-submissions')"
              >
                <History class="size-4" />
                <span class="toolbar-label">{{ t('problems.detail.mySubmissions') }}</span>
              </Button>
            </TooltipHint>
            <TooltipHint v-if="solutionsHref" :text="t('problems.solutions.title')">
              <Button
                variant="outline"
                size="sm"
                :aria-label="t('problems.solutions.title')"
                @click="router.push(solutionsHref)"
              >
                <BookOpen class="size-4" />
                <span class="toolbar-label">{{ t('problems.solutions.title') }}</span>
              </Button>
            </TooltipHint>
          </div>
        </div>

        <div
          ref="editorRef"
          class="min-h-0 flex-1 overflow-hidden rounded-t-xl border border-b-0 border-border bg-card"
        >
          <CodeEditor v-model="code" :language="language" :bordered="false" />
        </div>

        <div
          ref="consoleRef"
          class="relative z-10 flex shrink-0 flex-col overflow-visible rounded-b-xl border border-border bg-card"
          :style="consoleStyle"
          @focusin="onConsoleFocusIn"
          @focusout="onConsoleFocusOut"
        >
          <button
            type="button"
            data-slot="console-handle"
            class="absolute -top-3.5 left-1/2 z-20 flex h-3.5 w-16 -translate-x-1/2 cursor-pointer touch-none items-center justify-center rounded-t-[6px] border border-b-0 border-border bg-card text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
            :aria-label="
              consoleCollapsed
                ? t('problems.detail.selfTestExpand')
                : t('problems.detail.selfTestCollapse')
            "
            :aria-expanded="!consoleCollapsed"
            @click="onHandleClick"
            @pointerdown="onHandlePointerDown"
            @keydown="onResizeKeydown"
          >
            <ChevronDown
              class="size-3 transition-transform"
              :class="{ 'rotate-180': consoleCollapsed }"
            />
          </button>
          <div class="flex min-h-0 flex-1 flex-col">
            <div
              class="console-toolbar flex shrink-0 flex-wrap items-center gap-1.5 px-2 py-1.5"
              :class="consoleCollapsed ? '' : 'border-b border-border'"
            >
              <div role="tablist" class="flex items-center gap-0.5">
                <Button
                  :variant="activeTab === 'result' ? 'secondary' : 'ghost'"
                  size="xs"
                  class="px-1.5"
                  role="tab"
                  :aria-selected="activeTab === 'result'"
                  :class="activeTab === 'result' ? 'text-foreground' : 'text-muted-foreground'"
                  @click="onTabClick('result')"
                >
                  {{ t('problems.detail.selfTestResultTab') }}
                </Button>
                <Button
                  :variant="activeTab === 'input' ? 'secondary' : 'ghost'"
                  size="xs"
                  class="px-1.5"
                  role="tab"
                  :aria-selected="activeTab === 'input'"
                  :class="activeTab === 'input' ? 'text-foreground' : 'text-muted-foreground'"
                  @click="onTabClick('input')"
                >
                  {{ t('problems.detail.selfTestInputTab') }}
                </Button>
              </div>
              <span class="h-4 w-px shrink-0 bg-border" aria-hidden="true" />
              <TooltipHint :text="t('problems.detail.selfTestRun')">
                <span class="inline-flex">
                  <Button
                    variant="outline"
                    size="sm"
                    class="px-2"
                    :disabled="!code.trim() || selfTesting"
                    :aria-label="t('problems.detail.selfTestRun')"
                    @click="runSelfTest"
                  >
                    <Loader2 v-if="selfTesting" class="size-4 animate-spin" />
                    <Play v-else class="size-4" />
                    <span class="toolbar-label">{{ t('problems.detail.selfTestRun') }}</span>
                  </Button>
                </span>
              </TooltipHint>
              <div class="flex-1" />
              <TooltipHint :text="t('problems.detail.submit')">
                <span class="inline-flex">
                  <Button
                    size="sm"
                    class="px-2"
                    :disabled="submitDisabled || submitting"
                    :aria-label="t('problems.detail.submit')"
                    @click="emit('submit')"
                  >
                    <Loader2 v-if="submitting" class="size-4 animate-spin" />
                    <Send v-else class="size-4" />
                    <span class="toolbar-label">{{ t('problems.detail.submit') }}</span>
                  </Button>
                </span>
              </TooltipHint>
            </div>

            <div
              v-show="!consoleCollapsed && activeTab === 'result'"
              class="min-h-0 flex-1 overflow-auto p-3"
            >
              <div
                v-if="selfTesting"
                class="grid h-full place-items-center text-[13px] text-muted-foreground"
              >
                {{ t('problems.detail.selfTestRunning') }}
              </div>
              <div
                v-else-if="!selfTestResult"
                class="grid h-full place-items-center text-[13px] text-muted-foreground"
              >
                {{ t('problems.detail.selfTestEmptyHint') }}
              </div>
              <div v-else class="flex h-full min-h-0 flex-col gap-2">
                <div class="flex flex-wrap items-center gap-3">
                  <StatusTag :status="selfTestResult.status" />
                  <span class="text-[12px] text-muted-foreground tabular-nums">
                    {{ t('problems.submission.time') }}：{{
                      selfTestResult.time_used_ms == null
                        ? '-'
                        : `${selfTestResult.time_used_ms} ms`
                    }}
                  </span>
                  <span class="text-[12px] text-muted-foreground tabular-nums">
                    {{ t('problems.submission.memory') }}：{{
                      selfTestResult.memory_used_kb == null
                        ? '-'
                        : `${selfTestResult.memory_used_kb} KB`
                    }}
                  </span>
                </div>
                <pre
                  class="min-h-0 flex-1 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border px-3 py-2 font-mono text-[12.5px] leading-5"
                  :class="{
                    'text-destructive': selfTestResult.error_message,
                    'text-muted-foreground':
                      !selfTestResult.error_message && !selfTestResult.output,
                  }"
                  >{{
                    selfTestResult.error_message ||
                    selfTestResult.output ||
                    t('problems.detail.noOutput')
                  }}</pre>
              </div>
            </div>

            <div v-show="!consoleCollapsed && activeTab === 'input'" class="min-h-0 flex-1 p-3">
              <textarea
                v-model="selfTestInput"
                :placeholder="t('problems.detail.selfTestInputPlaceholder')"
                class="h-full w-full resize-none rounded-lg border border-border bg-transparent px-3 py-2 font-mono text-[12.5px] leading-5 outline-none placeholder:text-muted-foreground focus-visible:border-ring"
              />
            </div>
          </div>
        </div>

        <EditorSettingsDialog
          v-model:open="settingsOpen"
          :preferences="persistedEditorPreferences"
          :saving="savingEditorPrefs"
          @save="onEditorSettingsSave"
          @preview="onEditorSettingsPreview"
        />
      </section>
    </template>
  </SplitPane>
</template>

<style scoped>
.workbench-toolbar,
.console-toolbar {
  container-type: inline-size;
}

@container (max-width: 460px) {
  .toolbar-label {
    display: none;
  }
}
</style>
