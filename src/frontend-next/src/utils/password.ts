/**
 * 仅用于设置新密码；登录、旧密码验证不可规范化，以保留历史账户的字节语义。
 * 与后端一致，NFC 后的 Unicode 码点计数及 UTF-8 字节数分别用于长度和 bcrypt 上限。
 */
export function newPasswordError(password: string, confirmation: string): string | null {
  const normalized = password.normalize('NFC')
  if (Array.from(normalized).length < 6) return 'auth.passwordTooShort'
  // 拒绝孤立代理码点；TextEncoder 会将其替换为 U+FFFD，而后端 UTF-8 编码会拒绝。
  if (/[\uD800-\uDFFF]/u.test(normalized)) return 'auth.passwordInvalidUnicode'
  if (new TextEncoder().encode(normalized).length > 72) return 'auth.passwordTooLong'
  if (normalized !== confirmation.normalize('NFC')) return 'auth.passwordMismatch'
  return null
}
