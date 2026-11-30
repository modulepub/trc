/**
 * 当前页面栈是否可返回上一页。
 */
export function canNavigateBack(): boolean {
  try {
    return getCurrentPages().length > 1
  }
  catch {
    return false
  }
}

/**
 * 返回上一页；无历史栈时跳转到兜底路由。
 */
export function goPageBack(fallbackUrl: string): void {
  const fallback = fallbackUrl.trim()
  if (canNavigateBack()) {
    uni.navigateBack({
      fail: () => {
        if (!fallback)
          return
        uni.redirectTo({
          url: fallback,
          fail: () => {
            uni.reLaunch({ url: fallback })
          },
        })
      },
    })
    return
  }
  if (!fallback)
    return
  uni.redirectTo({
    url: fallback,
    fail: () => {
      uni.reLaunch({ url: fallback })
    },
  })
}
