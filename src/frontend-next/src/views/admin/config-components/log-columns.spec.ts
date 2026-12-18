import { isVNode } from 'vue'
import { describe, expect, it } from 'vitest'

import OverflowText from '@/components/common/OverflowText.vue'
import type { LoginLogRow, RequestLogRow } from '@/types'
import { loginLogColumns, requestLogColumns } from './log-columns'

describe('log column tooltips', () => {
  const ip = '2001:0db8:85a3:0000:0000:8a2e:0370:7334'
  const t = (key: string) => key

  it('passes the complete IPv6 address to the overflow tooltip in request and login logs', () => {
    const request = requestLogColumns(t).find(({ key }) => key === 'ip_address')
    const login = loginLogColumns(t).find(({ key }) => key === 'ip_address')
    const cells = [
      request?.cell?.({ ip_address: ip } as RequestLogRow, 0),
      login?.cell?.({ ip_address: ip } as LoginLogRow, 0),
    ]

    for (const cell of cells) {
      expect(isVNode(cell) && cell.type === OverflowText).toBe(true)
      expect(isVNode(cell) && cell.props?.text).toBe(ip)
      expect(isVNode(cell) && cell.props?.title).toBeUndefined()
    }
  })
})
