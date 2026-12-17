import { ref, shallowRef, watch, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useListQuery, type ListQueryField } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import type { PageResult } from '@/types'

export function useAdminPagedList<T>(
  filters: (ListQueryField & { ref: Ref<string> })[],
  fetchPage: (page: {
    page: number
    page_size: number
    keyword?: string
  }) => Promise<PageResult<T>>,
) {
  const { t } = useI18n()
  const rows = shallowRef<T[]>([])
  const loading = ref(false)
  const failure = ref('')
  const keyword = ref('')
  const draft = ref('')
  const sizes = [20, 50, 100]
  const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
    usePagination()
  const { sync } = useListQuery([
    { key: 'keyword', ref: keyword, defaultValue: '' },
    ...filters,
    { key: 'page', ref: page, type: 'number', defaultValue: 1 },
    {
      key: 'size',
      ref: pageSize,
      defaultValue: 20,
      parse: (v) => (sizes.includes(Number(v)) ? Number(v) : 20),
    },
  ])
  watch(
    keyword,
    (v) => {
      draft.value = v
    },
    { immediate: true },
  )

  async function load(): Promise<void> {
    const seq = beginLoad()
    loading.value = true
    failure.value = ''
    try {
      const result = await fetchPage({
        page: page.value,
        page_size: pageSize.value,
        keyword: keyword.value || undefined,
      })
      if (!isCurrent(seq)) return
      total.value = result.total
      const last = Math.max(1, Math.ceil(total.value / pageSize.value))
      if (page.value > last) {
        changePage(last)
        sync('replace')
        return
      }
      rows.value = result.items
    } catch (error) {
      if (!isCurrent(seq)) return
      rows.value = []
      total.value = 0
      failure.value = error instanceof Error ? error.message : t('common.loadFailed')
    } finally {
      if (isCurrent(seq)) loading.value = false
    }
  }
  watch([keyword, page, pageSize, ...filters.map((field) => field.ref)], load, { immediate: true })

  function search(): void {
    if (keyword.value === draft.value.trim() && page.value === 1) {
      void load()
      return
    }
    keyword.value = draft.value.trim()
    resetPage()
    sync()
  }

  function filter(): void {
    resetPage()
    sync()
  }
  function onPage(value: number): void {
    changePage(value)
    sync()
  }
  function onSize(value: number): void {
    changeSize(value)
    sync()
  }

  return {
    rows,
    loading,
    failure,
    draft,
    page,
    pageSize,
    sizes,
    total,
    load,
    search,
    filter,
    onPage,
    onSize,
  }
}
