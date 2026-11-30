/**
 * TG-boot StatusCodeEnum 持久化取值：仅 "0"（否）、"1"（是）。
 * YES/NO 仅为 Java 枚举常量名，不是 API 契约；比较时兼容误写的 YES/NO 字面量。
 */
export function isStatusYes(code: unknown): boolean {
  const value = String(code ?? '').trim().toUpperCase()
  return value === '1' || value === 'YES' || value === 'TRUE'
}

export function isStatusNo(code: unknown): boolean {
  const value = String(code ?? '').trim().toUpperCase()
  return value === '0' || value === 'NO' || value === 'FALSE'
}

export function yesNoLabel(code: unknown, yesText = '是', noText = '否'): string {
  return isStatusYes(code) ? yesText : noText
}

export function settledLabel(code: unknown, doneText = '已完成', pendingText = '未完成'): string {
  return isStatusYes(code) ? doneText : pendingText
}
