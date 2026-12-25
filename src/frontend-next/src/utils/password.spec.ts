import { describe, expect, it } from 'vitest'
import { newPasswordError } from './password'

describe('newPasswordError', () => {
  it.each(['中文密码测试', '中'.repeat(24), '😀'.repeat(18), 'a'.repeat(72), 'e\u0301'.repeat(36)])(
    '接受 NFC 后有效的 Unicode 密码 %s',
    (password) => expect(newPasswordError(password, password)).toBeNull(),
  )

  it.each(['中'.repeat(5), '😀'.repeat(5), 'e\u0301'.repeat(5)])(
    '按码点计数而非 UTF-16 长度 %s',
    (password) => expect(newPasswordError(password, password)).toBe('auth.passwordTooShort'),
  )

  it.each(['中'.repeat(25), '😀'.repeat(19), 'a'.repeat(73)])(
    '按 NFC 后的 UTF-8 字节数限制 %s',
    (password) => expect(newPasswordError(password, password)).toBe('auth.passwordTooLong'),
  )

  it('确认密码只比较 NFC，不折叠全半角或忽略空格', () => {
    expect(newPasswordError('中文密码五e\u0301', '中文密码五é')).toBeNull()
    expect(newPasswordError('中文密码五Ａ', '中文密码五A')).toBe('auth.passwordMismatch')
    expect(newPasswordError('中文密码五Ａ', '中文密码五Ａ ')).toBe('auth.passwordMismatch')
    expect(newPasswordError('中文密码五Ａ', '中文密碼五Ａ')).toBe('auth.passwordMismatch')
    expect(newPasswordError('中文密码五\ud800', '中文密码五\ud800')).toBe('auth.passwordInvalidUnicode')
  })
})
