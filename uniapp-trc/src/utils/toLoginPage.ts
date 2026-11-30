import { debounce } from '@/utils/debounce'

/**
 * 模板请求层在会话失效时会调用这里。
 * 节点浏览器没有登录页，不能再跳去已删除的中台登录。
 */
export const toLoginPage = debounce((_options?: { mode?: string }) => {}, 500)
