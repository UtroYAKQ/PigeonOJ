<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { inbox, type Person, type Settings } from '@/api/inbox'
import { message } from '@/utils/feedback'
import { Button } from '@/components/ui/button'
import { failure } from './poll'
const { t } = useI18n()
const settings = ref<Settings>()
const blocked = ref<Person[]>([])
const fields = ['solution_comment', 'plaza_comment', 'comment_reply'] as const
const saving = ref(false),
  loading = ref(true)
async function load() {
  loading.value = true
  try {
    ;[settings.value, blocked.value] = await Promise.all([inbox.settings(), inbox.blocks()])
  } catch (e) {
    failure(e)
  } finally {
    loading.value = false
  }
}
onMounted(load)
async function save() {
  if (!settings.value) return
  saving.value = true
  try {
    await inbox.save(settings.value)
    message.success(t('inbox.saved'))
  } catch (e) {
    failure(e)
  } finally {
    saving.value = false
  }
}
async function unblock(id: string) {
  try {
    await inbox.block(id, false)
    blocked.value = blocked.value.filter((u) => u.id !== id)
  } catch (e) {
    failure(e)
  }
}
</script>
<template>
  <div v-if="settings" class="space-y-6 overflow-auto py-2 text-sm">
    <fieldset class="space-y-3">
      <legend class="mb-3 font-semibold">{{ t('inbox.events') }}</legend>
      <label v-for="key in fields" :key="key" class="flex items-center gap-2"
        ><input v-model="settings[key]" type="checkbox" />{{ t(`inbox.notify.${key}`) }}</label
      >
    </fieldset>
    <fieldset class="space-y-3">
      <legend class="mb-3 font-semibold">{{ t('inbox.who') }}</legend>
      <label
        v-for="mode in ['all', 'following', 'none']"
        :key="mode"
        class="flex items-center gap-2"
        ><input v-model="settings.receive" type="radio" :value="mode" />{{
          t(`inbox.${mode}`)
        }}</label
      >
    </fieldset>
    <Button :disabled="saving" @click="save">{{ t('inbox.save') }}</Button>
    <section class="max-w-lg border-t pt-5">
      <h3 class="mb-3 font-semibold">{{ t('inbox.blocks') }}</h3>
      <p v-if="!blocked.length" class="text-muted-foreground">{{ t('inbox.noBlocks') }}</p>
      <div v-for="u in blocked" :key="u.id" class="flex items-center justify-between py-1">
        {{ u.nickname || '—'
        }}<Button size="sm" variant="outline" @click="unblock(u.id)">{{
          t('inbox.unblock')
        }}</Button>
      </div>
    </section>
  </div>
  <div v-else class="list-empty">{{ t(loading ? 'common.loading' : 'common.loadFailed') }}</div>
</template>
