<script setup lang="ts">
import { computed, nextTick, onActivated, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useMediaQuery, useResizeObserver } from '@vueuse/core'
import { useI18n } from 'vue-i18n'

// Optional editor fonts travel with the lazy editor chunk, not the app shell.
import '@fontsource/fira-code/400.css'
import '@fontsource/cascadia-code/400.css'
import '@fontsource/source-code-pro/400.css'
import '@fontsource/ibm-plex-mono/400.css'

import { Compartment, EditorState, type Extension } from '@codemirror/state'
import {
  EditorView,
  crosshairCursor,
  drawSelection,
  dropCursor,
  highlightActiveLine,
  highlightActiveLineGutter,
  highlightSpecialChars,
  keymap,
  lineNumbers,
  rectangularSelection,
} from '@codemirror/view'
import {
  acceptCompletion,
  autocompletion,
  closeBrackets,
  closeBracketsKeymap,
  completionKeymap,
} from '@codemirror/autocomplete'
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands'
import { bracketMatching, foldGutter, foldKeymap, indentOnInput, indentUnit } from '@codemirror/language'
import { highlightSelectionMatches, searchKeymap } from '@codemirror/search'

import { problemCompletionSource } from '@/editor/completions'
import { createFoldMarker } from '@/editor/foldMarker'
import {
  DEFAULT_EDITOR_FONT_FAMILY,
  DEFAULT_EDITOR_FONT_SIZE,
  clampEditorFontSize,
  type EditorPreferences,
} from '@/editor/editorPreferences'
import { isEditorThemeValue } from '@/editor/editorThemeOptions'
import { editorThemeExtension } from '@/editor/editorThemes'
import { languageExtension } from '@/editor/languages'
import { syntaxLinter } from '@/editor/lint'
import { autoHeightTheme, editorBaseTheme, themeExtension } from '@/editor/theme'
import type { ProblemLanguage } from '@/types'
import { editorFontOption } from '@/constants/editorFonts'
import { useEditorPreferences } from '@/composables/useEditorPreferences'
import { useUserStore } from '@/stores/user'

const props = withDefaults(
  defineProps<{
    modelValue: string
    language: ProblemLanguage
    readOnly?: boolean
    /** 高度随内容自适应，不在编辑器内部产生滚动条 */
    autoHeight?: boolean
    /** 是否自带边框与圆角；外层统一框场景传 false（默认 true，兼容其它页面） */
    bordered?: boolean
  }>(),
  { readOnly: false, autoHeight: false, bordered: true },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const userStore = useUserStore()
const { editorTheme, editorPreview } = useEditorPreferences()
const { t } = useI18n()
const host = ref<HTMLElement>()
let view: EditorView | undefined
let themeObserver: MutationObserver | undefined

/** 自适应高度时的最小可视高度，空代码也保留可编辑区域 */
const AUTO_HEIGHT_MIN = 360
const autoHeightPx = ref(AUTO_HEIGHT_MIN)

const langKey: Partial<Record<ProblemLanguage, 'cpp' | 'python' | 'java'>> = {
  cpp17: 'cpp',
  'python3.12': 'python',
  java21: 'java',
}

/** 窄屏自动换行，避免手机/平板上代码必须横向拖动 */
const isNarrow = useMediaQuery('(max-width: 640px)')
const activeEditorPreferences = computed<EditorPreferences>(() => {
  const preview = editorPreview.value
  const user = userStore.user
  const userTheme = user?.editor_theme

  return {
    theme: preview?.theme ?? (isEditorThemeValue(userTheme) ? userTheme : editorTheme.value),
    fontFamily: preview?.fontFamily ?? user?.editor_font_family ?? DEFAULT_EDITOR_FONT_FAMILY,
    fontSize: clampEditorFontSize(
      preview?.fontSize ?? user?.editor_font_size ?? DEFAULT_EDITOR_FONT_SIZE,
    ),
  }
})

const fontOption = computed(() => editorFontOption(activeEditorPreferences.value.fontFamily))
const fontSize = computed(() => activeEditorPreferences.value.fontSize)
const activeEditorTheme = computed(() => activeEditorPreferences.value.theme)


const hostStyle = computed<Record<string, string>>(() => {
  const style: Record<string, string> = {
    '--cm-font-family': fontOption.value.stack,
    '--cm-font-size': `${fontSize.value}px`,
    '--cm-ligatures': fontOption.value.ligatures ? 'normal' : 'none',
  }
  if (props.autoHeight) style.height = `${autoHeightPx.value}px`
  return style
})

function isDark(): boolean {
  return document.documentElement.classList.contains('dark')
}

function editorThemeConf(): Extension {
  if (activeEditorTheme.value === 'default') return themeExtension(isDark())
  return [editorThemeExtension(activeEditorTheme.value, isDark()), editorBaseTheme]
}

function languageConf(language: ProblemLanguage): Extension {
  return [

    autocompletion({
      override: langKey[language] ? [problemCompletionSource(langKey[language])] : undefined,
      activateOnTyping: true,
    }),
  ]
}

function readOnlyConf(readOnly: boolean): Extension {
  return [EditorState.readOnly.of(readOnly), EditorView.editable.of(!readOnly)]
}

function wrapConf(narrow: boolean): Extension {
  return narrow ? EditorView.lineWrapping : []
}

const themeCompartment = new Compartment()
const languageCompartment = new Compartment()
const syntaxCompartment = new Compartment()

async function loadSyntax(language: ProblemLanguage) {
  try {
    const syntax = await languageExtension(language)
    if (props.language === language) view?.dispatch({ effects: syntaxCompartment.reconfigure(syntax) })
  } catch (error) {
    console.warn('Failed to load editor language', error)
  }
}
const wrapCompartment = new Compartment()
const readOnlyCompartment = new Compartment()

function syncAutoHeight(target: EditorView): void {
  if (!props.autoHeight) return
  autoHeightPx.value = Math.max(target.contentHeight + 20, AUTO_HEIGHT_MIN)
}

const baseExtensions: Extension[] = [
  lineNumbers(),
  foldGutter({ markerDOM: createFoldMarker }),
  highlightActiveLine(),
  highlightActiveLineGutter(),
  highlightSpecialChars(),
  drawSelection(),
  dropCursor(),
  rectangularSelection(),
  crosshairCursor(),
  history(),
  indentOnInput(),
  bracketMatching(),
  closeBrackets(),
  highlightSelectionMatches(),
  EditorState.tabSize.of(4),
  // 缩进固定 4 空格（未显式设置时按语言默认，cpp/java 可能落到 2）
  indentUnit.of('    '),
  keymap.of([
    ...closeBracketsKeymap,
    ...defaultKeymap,
    ...historyKeymap,
    ...foldKeymap,
    ...completionKeymap,
    // 补全弹窗打开时 Tab 接受补全；没有补全时 acceptCompletion 返回 false，自动落到下面的缩进
    { key: 'Tab', run: acceptCompletion },
    ...searchKeymap,
    indentWithTab,
  ]),
  EditorView.updateListener.of((update) => {
    if (update.docChanged) emit('update:modelValue', update.state.doc.toString())
    if (props.autoHeight && (update.docChanged || update.geometryChanged))
      syncAutoHeight(update.view)
  }),
]

let measureFrame: number | undefined

/** 合并同一帧内的多次重排请求，避免拖拽分栏 / 展开控制台时抖动 */
function relayout(): void {
  if (measureFrame !== undefined) return
  measureFrame = requestAnimationFrame(() => {
    measureFrame = undefined
    view?.requestMeasure()
  })
}

onMounted(() => {
  if (!host.value) return
  view = new EditorView({
    parent: host.value,
    state: EditorState.create({
      doc: props.modelValue,
      extensions: [
        baseExtensions,
        syntaxLinter(t('problems.detail.syntaxError')),
        themeCompartment.of(editorThemeConf()),
        syntaxCompartment.of([]),
        languageCompartment.of(languageConf(props.language)),
        wrapCompartment.of(wrapConf(isNarrow.value)),
        readOnlyCompartment.of(readOnlyConf(props.readOnly)),
        props.autoHeight ? autoHeightTheme : [],
      ],
    }),
  })
  syncAutoHeight(view)
  themeObserver = new MutationObserver(() => {
    view?.dispatch({ effects: themeCompartment.reconfigure(editorThemeConf()) })
  })
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
  void loadSyntax(props.language)
  // 首次挂载时父容器从 0 变为实际高度；字体加载完成后再测量一次
  relayout()
  void document.fonts?.ready.then(() => relayout())
})

useResizeObserver(host, relayout)

onActivated(() => {
  // keep-alive 页面返回时容器尺寸可能已变化
  void nextTick().then(relayout)
})

watch(isNarrow, (narrow) => {
  view?.dispatch({ effects: wrapCompartment.reconfigure(wrapConf(narrow)) })
  relayout()
})

watch(
  () => [fontOption.value.value, fontSize.value] as const,
  () => {
    void nextTick().then(relayout)
  },
)
watch(
  () => props.language,
  (value) => {
    view?.dispatch({ effects: [languageCompartment.reconfigure(languageConf(value)), syntaxCompartment.reconfigure([])] })
    void loadSyntax(value)
  },
)
watch(
  () => props.modelValue,
  (value) => {
    if (!view) return
    const current = view.state.doc.toString()
    if (value !== current) {
      view.dispatch({ changes: { from: 0, to: current.length, insert: value } })
    }
  },
)
watch(
  () => props.readOnly,
  (value) => {
    view?.dispatch({ effects: readOnlyCompartment.reconfigure(readOnlyConf(value ?? false)) })
  },
)
watch(
  () => props.autoHeight,
  () => {
    if (view) syncAutoHeight(view)
    relayout()
  },
)
watch(activeEditorTheme, () => {
  view?.dispatch({ effects: themeCompartment.reconfigure(editorThemeConf()) })
})

onBeforeUnmount(() => {
  themeObserver?.disconnect()
  if (measureFrame !== undefined) cancelAnimationFrame(measureFrame)
  view?.destroy()
  view = undefined
})
</script>

<template>
  <div
    ref="host"
    class="code-surface w-full overflow-hidden"
    :class="[
      autoHeight ? undefined : 'h-full min-h-0',
      bordered ? 'rounded-lg border border-border' : undefined,
    ]"
    :style="hostStyle"
  />
</template>