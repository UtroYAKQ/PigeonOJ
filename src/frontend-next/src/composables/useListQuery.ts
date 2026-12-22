import { getCurrentInstance, onActivated, onDeactivated, ref, watch, type Ref } from 'vue'
import { useRoute, useRouter, type LocationQuery } from 'vue-router'

export interface ListQueryField<T = any> {
  key: string
  ref?: Ref<T>
  get?: () => T
  set?: (value: T) => void
  type?: 'string' | 'number' | 'boolean' | 'string-array'
  defaultValue?: T
  parse?: (raw: string | undefined) => T
  serialize?: (value: T) => string | undefined
}

export interface UseListQueryOptions {
  onChange?: (keys: string[]) => void
}

type QueryMode = 'push' | 'replace'

function rawQuery(query: LocationQuery, key: string): string | undefined {
  const value = query[key]
  if (Array.isArray(value)) return value[0] ?? undefined
  return value ?? undefined
}

function normalizeStrings(value: unknown): string[] {
  const values = Array.isArray(value) ? value : [value]
  return [
    ...new Set(
      values.filter((item): item is string => typeof item === 'string' && item.length > 0),
    ),
  ]
}

function parseField<T>(field: ListQueryField<T>, raw: string | undefined): T {
  if (field.parse) return field.parse(raw)
  if (raw === undefined || raw === '') return field.defaultValue as T
  if (field.type === 'number') {
    const value = Number(raw)
    const valid =
      Number.isInteger(value) &&
      value >= 0 &&
      !(typeof field.defaultValue === 'number' && field.defaultValue >= 1 && value < 1)
    return (valid ? value : field.defaultValue) as T
  }
  if (field.type === 'boolean') {
    return (
      raw === '1' || raw === 'true'
        ? true
        : raw === '0' || raw === 'false'
          ? false
          : field.defaultValue
    ) as T
  }
  return raw as T
}

function serializeField<T>(field: ListQueryField<T>, value: T): string | string[] | undefined {
  if (field.type === 'string-array') {
    const values = normalizeStrings(value)
    return values.length ? (values.length === 1 ? values[0] : values) : undefined
  }
  if (field.serialize) return field.serialize(value)
  if (value === undefined || value === null || value === '') return undefined
  if (field.defaultValue !== undefined && value === field.defaultValue) return undefined
  if (typeof value === 'boolean') return value ? '1' : '0'
  return String(value)
}

function fieldValue<T>(field: ListQueryField<T>): T {
  return field.get ? field.get() : (field.ref!.value as T)
}

function setFieldValue<T>(field: ListQueryField<T>, value: T): void {
  if (field.set) field.set(value)
  else field.ref!.value = value
}

function signature(query: LocationQuery): string {
  return Object.entries(query)
    .filter(([, value]) => value !== undefined && value !== null)
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([key, value]) => JSON.stringify([key, normalizeStrings(value)]))
    .join('&')
}

export function useListQuery(fields: ListQueryField[], options: UseListQueryOptions = {}) {
  const route = useRoute()
  const router = useRouter()

  function apply(query: LocationQuery): string[] {
    const changed: string[] = []
    for (const field of fields) {
      const next =
        field.type === 'string-array'
          ? normalizeStrings(query[field.key])
          : parseField(field, rawQuery(query, field.key))
      const current = fieldValue(field)
      if (
        current === next ||
        (field.type === 'string-array' && JSON.stringify(current) === JSON.stringify(next))
      )
        continue
      setFieldValue(field, next)
      changed.push(field.key)
    }
    return changed
  }

  function build(): LocationQuery {
    const query: LocationQuery = { ...route.query }
    for (const field of fields) {
      const value = serializeField(field, fieldValue(field))
      if (value === undefined) delete query[field.key]
      else query[field.key] = value
    }
    return query
  }

  apply(route.query)

  // KeepAlive 页面失活后仍会保留 watcher；若继续监听 route.query，
  // 其它页面的翻页 / 搜索会被误当成自己的筛选变化并发请求。
  const active = ref(true)
  if (getCurrentInstance()) {
    onDeactivated(() => {
      active.value = false
    })
    onActivated(() => {
      active.value = true
      const changed = apply(route.query)
      if (changed.length) options.onChange?.(changed)
    })
  }

  let syncingSignature: string | null = null

  watch(
    () => route.query,
    (query) => {
      if (!active.value) return
      const changed = apply(query)
      if (!changed.length) return
      // 页面内 sync → 路由更新会再次进入本 watcher；此时数据已由页面显式 load，
      // 不再回调 onChange，避免筛选/翻页每次发两次请求。浏览器前进/后退仍走 onChange。
      if (syncingSignature !== null && signature(query) === syncingSignature) {
        syncingSignature = null
        return
      }
      options.onChange?.(changed)
    },
    { deep: true },
  )

  function sync(mode: QueryMode = 'push'): void {
    const query = build()
    const target = signature(query)
    if (target === signature(route.query)) return
    syncingSignature = target
    const navigation = router[mode]({ path: route.path, query })
    if (navigation && typeof navigation.finally === 'function') {
      void navigation.finally(() => {
        if (syncingSignature === target) syncingSignature = null
      })
    }
  }

  return { sync, apply, build }
}
