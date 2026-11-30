/**
 * 中台不做用户端登录弹窗拦截。页面鉴权由 manage 自己的 useManagePageGuard 负责。
 */
import { tabbarStore } from '@/tabbar/store'
import { getLastPage, parseUrlToObj } from '@/utils/index'

export const navigateToInterceptor = {
  invoke(options: { url?: string, query?: Record<string, string> }) {
    const url = typeof options?.url === 'string' ? options.url : ''
    if (!url.trim())
      return true
    let { path } = parseUrlToObj(url)
    if (!path.startsWith('/')) {
      const currentPath = getLastPage()?.route || ''
      const normalizedCurrentPath = currentPath.startsWith('/') ? currentPath : `/${currentPath}`
      const baseDir = normalizedCurrentPath.substring(0, normalizedCurrentPath.lastIndexOf('/'))
      path = `${baseDir}/${path}`
    }
    tabbarStore.setAutoCurIdx(path)
    return true
  },
}

export const routeInterceptor = {
  install() {
    uni.addInterceptor('navigateTo', navigateToInterceptor)
    uni.addInterceptor('reLaunch', navigateToInterceptor)
    uni.addInterceptor('redirectTo', navigateToInterceptor)
    uni.addInterceptor('switchTab', navigateToInterceptor)
  },
}
