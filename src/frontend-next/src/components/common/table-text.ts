import type { InjectionKey } from 'vue'

/** Table cells show the complete value; the same components elsewhere retain their original preview. */
export const wrapTableText: InjectionKey<boolean> = Symbol('wrapTableText')
