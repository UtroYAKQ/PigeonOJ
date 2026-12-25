import { ref, watch } from 'vue'

export function useRowReorder(disabled: () => boolean, reorder: (from: number, to: number) => void) {
  /** 原生 HTML5 拖拽（零依赖）：拖起行半透明，目标行顶部插入线指示落点 */
  const dragIndex = ref<number | null>(null)
  const overIndex = ref<number | null>(null)

  function resetDrag(): void {
    dragIndex.value = null
    overIndex.value = null
  }

  function onDragStart(index: number, event: Event): void {
    if (disabled()) return
    const dragEvent = event as DragEvent
    dragIndex.value = index
    if (dragEvent.dataTransfer) {
      // dataTransfer 必须写入数据，否则 Firefox 不触发 dragover / drop
      dragEvent.dataTransfer.effectAllowed = 'move'
      dragEvent.dataTransfer.setData('text/plain', String(index))
    }
  }

  function onDragOver(index: number, event: Event): void {
    if (disabled() || dragIndex.value === null) return
    event.preventDefault()
    const dragEvent = event as DragEvent
    if (dragEvent.dataTransfer) dragEvent.dataTransfer.dropEffect = 'move'
    if (overIndex.value !== index) overIndex.value = index
  }

  function onDrop(index: number): void {
    if (disabled() || dragIndex.value === null) {
      resetDrag()
      return
    }
    const from = dragIndex.value
    resetDrag()
    if (from !== index) reorder(from, index)
  }

  watch(
    disabled,
    (disabled) => {
      if (disabled) resetDrag()
    },
  )

  return { dragIndex, overIndex, resetDrag, onDragStart, onDragOver, onDrop }
}
