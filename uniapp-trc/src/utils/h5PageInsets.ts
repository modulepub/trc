/** 内嵌在 App / 小程序 web-view 中（宿主已有导航栏） */
export function isEmbeddedInHostWebview(): boolean {
  if (typeof window === 'undefined')
    return false
  try {
    if (window.self !== window.top)
      return true
  }
  catch {
    return true
  }
  const q = String(window.location?.search ?? '')
  const hash = String(window.location?.hash ?? '')
  return /[?&#]tgEmbed=host\b/i.test(q) || /[?&#]tgEmbed=host\b/i.test(hash)
}

/**
 * H5 子页顶部内边距：独立打开时叠加 safe-area；嵌入宿主 web-view 时仅保留基础间距。
 */
export function h5ContentPaddingTop(base = '28rpx'): string {
  if (isEmbeddedInHostWebview())
    return base
  return `calc(${base} + env(safe-area-inset-top, 0px))`
}

export function h5ContentPaddingBottom(base = '48rpx'): string {
  return `calc(${base} + env(safe-area-inset-bottom, 0px))`
}
