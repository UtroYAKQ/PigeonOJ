<script setup lang="ts">
/**
 * 系统配置（/admin/configs）：按域（site / auth_email / team / contest / sandbox / log / community）
 * 读取并编辑 system_configs（docs/contracts.md §12）。
 * 旧版为单文件 610 行（数据表 + 单弹窗）；现按分类导航 + 行式配置列表拆分，
 * 编辑器按配置键分流到 config-components/，站点域保存后触发热更新事件。
 */
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import * as adminApi from '@/api/admin'
import LineList from '@/components/common/LineList.vue'
import PageShell from '@/components/common/PageShell.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import { configCategories } from '@/constants/dict'
import { useAppStore } from '@/stores/app'
import { message } from '@/utils/feedback'
import type { ConfigCategory, SystemConfigItem } from '@/types'
import LanguageRatios from './config-components/LanguageRatios.vue'
import ConfigCategoryNav from './config-components/ConfigCategoryNav.vue'
import ConfigEditorDialog from './config-components/ConfigEditorDialog.vue'
import ConfigItemRow from './config-components/ConfigItemRow.vue'
import { isHiddenConfig } from './config-components/config-meta'

const { t } = useI18n()
const appStore = useAppStore()

const categories = computed(() =>
  configCategories().map((item) => ({ value: item.value as ConfigCategory, label: item.label })),
)
const activeCategory = ref<ConfigCategory>('site')
const items = ref<SystemConfigItem[]>([])
const loading = ref(false)
const saving = ref(false)
const rowSaving = ref<Record<string, boolean>>({})
const editorOpen = ref(false)
const editing = ref<SystemConfigItem | null>(null)

/** 分类切换竞态守卫：快速连点时只接受最后一次请求的结果 */
let loadSeq = 0

async function load(): Promise<void> {
  const seq = ++loadSeq
  loading.value = true
  try {
    const rows = await adminApi.adminListConfigs(activeCategory.value)
    if (seq !== loadSeq) return
    items.value = rows.filter((row) => !isHiddenConfig(row.config_key))
  } catch (error) {
    if (seq !== loadSeq) return
    items.value = []
    message.error(error instanceof Error ? error.message : t('config.loadFailed'))
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function switchCategory(value: ConfigCategory): void {
  if (activeCategory.value === value) return
  activeCategory.value = value
  items.value = []
  void load()
}

function openEditor(item: SystemConfigItem): void {
  editing.value = item
  editorOpen.value = true
}

function setRowSaving(id: string, value: boolean): void {
  const next = { ...rowSaving.value }
  if (value) next[id] = true
  else delete next[id]
  rowSaving.value = next
}

async function persistUpdate(item: SystemConfigItem, value: unknown): Promise<void> {
  const rows = await adminApi.adminUpdateConfigs([{ id: item.id, config_value: value }])
  const updated = rows.find((row) => row.id === item.id) ?? { ...item, config_value: value }
  items.value = items.value.map((row) => (row.id === updated.id ? updated : row))
  message.success(t('config.saveSuccess'))
  if (item.category === 'site') await appStore.loadSiteConfig()
}

async function saveItem(item: SystemConfigItem, value: unknown): Promise<void> {
  if (rowSaving.value[item.id]) return
  setRowSaving(item.id, true)
  try {
    await persistUpdate(item, value)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('config.saveFailed'))
  } finally {
    setRowSaving(item.id, false)
  }
}

async function save(value: unknown): Promise<void> {
  if (!editing.value) return
  saving.value = true
  try {
    await persistUpdate(editing.value, value)
    editorOpen.value = false
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('config.saveFailed'))
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <PageShell :title="t('nav.configs')">
    <template #actions>
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
    </template>

    <div class="grid gap-8 lg:grid-cols-[208px_minmax(0,1fr)] lg:items-start">
      <ConfigCategoryNav
        :categories="categories"
        :model-value="activeCategory"
        @update:model-value="switchCategory"
      />

      <section class="min-w-0">
        <div class="flex items-baseline gap-2">
          <h2 class="text-lg font-medium">{{ t('config.sectionTitle') }}</h2>
          <span v-if="!loading" class="text-[13px] tabular-nums text-muted-foreground">
            {{ items.length }}
          </span>
        </div>
        <p class="mt-1 text-sm leading-5 text-muted-foreground">
          {{ t('config.sectionHint') }}
        </p>
        <div class="my-5 h-px bg-border" role="separator" />

        <LineList
          :items="items"
          :loading="loading"
          :empty-text="t('config.empty')"
          :get-key="(item: SystemConfigItem) => item.id"
        >
          <template #skeleton>
            <div class="grid min-h-[260px] place-items-center">
              <Loader2 class="size-6 animate-spin text-muted-foreground" />
            </div>
          </template>
          <template #item="{ item }">
            <ConfigItemRow
              :item="item"
              :saving="rowSaving[item.id] === true"
              @save="saveItem(item, $event)"
              @edit="openEditor(item)"
            />
          </template>
        </LineList>
        <LanguageRatios v-if="activeCategory === 'sandbox' && !loading" />
      </section>
    </div>

    <ConfigEditorDialog v-model:open="editorOpen" :item="editing" :saving="saving" @save="save" />
  </PageShell>
</template>
