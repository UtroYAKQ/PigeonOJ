import { h, ref, watch, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { adminDelete, adminDeletableIds, type DeletionKind } from '@/api/admin'
import { Trash2 } from '@lucide/vue'
import IconActionButton from '@/components/common/IconActionButton.vue'
import { confirmAsyncDialog, message } from '@/utils/feedback'

type Item = { id: string; title: string }

export function useAdminDeletion(
  kind: DeletionKind,
  rows: Ref<Item[]>,
  reload: () => Promise<void>,
) {
  const { t } = useI18n()
  const eligible = ref(new Set<string>())
  watch(rows, async (items, _, onCleanup) => {
    eligible.value = new Set()
    if (!items.length) return
    let current = true
    onCleanup(() => {
      current = false
    })
    try {
      const ids = await adminDeletableIds(
        kind,
        items.map((item) => item.id),
      )
      if (current) eligible.value = new Set(ids)
    } catch (error) {
      if (current) message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    }
  })

  return (item: Item) =>
    h('span', { onClick: (event: MouseEvent) => event.stopPropagation() }, [
      h(IconActionButton, {
        icon: Trash2,
        label: t('action.delete'),
        disabled: !eligible.value.has(item.id),
        onClick: () =>
          confirmAsyncDialog({
            title: t('action.delete'),
            content: t(`adminDeletion.${kind}`, { title: item.title }),
            positiveText: t('action.delete'),
            danger: true,
            action: () => adminDelete(kind, item.id),
            successMessage: t('common.success'),
            onAfterSuccess: () => void reload(),
          }),
      }),
    ])
}
