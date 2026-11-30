import type { IJumpOptions } from '@/utils/jump.types'
import { isTabBarConfiguredPath, openTabBarPage } from '@/utils/tabBarNavigate'

export type { IJumpOptions } from '@/utils/jump.types'

function isHttpUrl(s: string) {
  return /^https?:\/\//i.test(s)
}

function normalizeInternalPath(path: string) {
  const p = path.trim()
  if (!p)
    return '/'
  return p.startsWith('/') ? p : `/${p}`
}

/** 将 `h5:` 前缀或历史短路径解析为本工程站内 uni 路径 */
function resolveH5PrefixedPath(h5Prefixed: string): string {
  const remainder = h5Prefixed.replace(/^h5:/i, '').trim() || '/'
  if (isHttpUrl(remainder))
    return remainder
  const path = normalizeInternalPath(remainder)
  if (path.startsWith('/pages/') || path.startsWith('/pages-sub/'))
    return path
  return `/pages/h5${path}`
}

function openExternalUrl(url: string) {
  if (typeof window !== 'undefined') {
    window.location.assign(url)
    return
  }
  uni.showToast({
    title: '暂不支持外链跳转',
    icon: 'none',
  })
}

/**
 * 统一跳转：http(s) 外链用浏览器打开；`h5:` 前缀解析为站内 `/pages/dating/h5/*` 等路径；其余按 uni 页路径跳转。
 * 站内路径若 `requireLogin` 或位于需登录名单，未登录时在当前页弹出登录弹窗，成功后继续本次跳转或刷新当前页。
 */
export function jump(pathOrUrl: string, _title = '详情', options?: IJumpOptions) {
  const raw = pathOrUrl?.trim()
  if (!raw) {
    uni.showToast({
      title: '跳转地址不能为空',
      icon: 'none',
    })
    return
  }

  if (isHttpUrl(raw)) {
    openExternalUrl(raw)
    return
  }

  const internalPath = normalizeInternalPath(/^h5:/i.test(raw) ? resolveH5PrefixedPath(raw) : raw)
  const pathOnly = internalPath.split('?')[0]

  if (isTabBarConfiguredPath(pathOnly)) {
    openTabBarPage(internalPath)
    return
  }

  if (options?.replace) {
    uni.redirectTo({ url: internalPath })
  }
  else {
    uni.navigateTo({ url: internalPath })
  }
}

/**
 * 无需登录校验的跳转（短链落地等场景）。
 * @returns 是否发起成功
 */
export function jumpNoLogin(
  pathOrUrl: string,
  mode: 'navigateTo' | 'redirectTo' = 'navigateTo',
): Promise<boolean> {
  const raw = pathOrUrl?.trim()
  if (!raw)
    return Promise.resolve(false)
  if (isHttpUrl(raw)) {
    openExternalUrl(raw)
    return Promise.resolve(true)
  }
  const internalPath = normalizeInternalPath(/^h5:/i.test(raw) ? resolveH5PrefixedPath(raw) : raw)
  const pathOnly = internalPath.split('?')[0]

  if (isTabBarConfiguredPath(pathOnly)) {
    openTabBarPage(internalPath)
    return Promise.resolve(true)
  }

  return new Promise((resolve) => {
    const api = mode === 'redirectTo' ? uni.redirectTo : uni.navigateTo
    api({
      url: internalPath,
      success: () => resolve(true),
      fail: () => {
        if (mode === 'redirectTo') {
          uni.reLaunch({
            url: internalPath,
            success: () => resolve(true),
            fail: () => resolve(false),
          })
          return
        }
        resolve(false)
      },
    })
  })
}

/**
 * 兼容 CMS / 消息等动态链接：将历史 H5 相对路径规范为本工程站内 uni 路径。
 */
export function toH5JumpableLink(link: string): string {
  const t = String(link || '').trim()
  if (!t)
    return t
  if (t.startsWith('/pages-sub/legal/'))
    return t.replace(/^\/pages-sub\/legal\//, '/pages/pl/legal/')
  if (t.startsWith('/pages-sub/'))
    return t
  if (t.startsWith('/pages/'))
    return t
  if (isHttpUrl(t))
    return t
  if (/^h5:/i.test(t))
    return resolveH5PrefixedPath(t)
  return `/pages/h5${normalizeInternalPath(t)}`
}
