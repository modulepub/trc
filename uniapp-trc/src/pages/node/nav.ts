export const NODE_MENUS = [
  { key: 'overview', label: '首页', path: '/pages/node/index' },
  { key: 'blocks', label: '区块', path: '/pages/node/blocks/index' },
  { key: 'txs', label: '交易', path: '/pages/node/txs/index' },
  { key: 'account', label: '账户', path: '/pages/node/account/index' },
  { key: 'contracts', label: '合约', path: '/pages/node/contracts/index' },
  { key: 'transfer', label: '转账', path: '/pages/node/transfer/index' },
  { key: 'console', label: '节点', path: '/pages/node/console/index' },
] as const

export const MINE_PATH = '/pages/node/mine/index'

/** 文档站的白皮书章节；GitHub 仓库地址 */
export const DOCS_WHITEPAPER = 'https://module.pub/blockchain/trc/#第二部分-白皮书-time-river-consensus'
export const GIT_REPO = 'https://github.com/modulepub/trc'

export function openExternal(url: string) {
  // #ifdef H5
  window.open(url, '_blank', 'noopener')
  // #endif
  // #ifndef H5
  uni.setClipboardData({
    data: url,
    success() {
      uni.showToast({ title: '链接已复制', icon: 'none' })
    },
  })
  // #endif
}

export type NodeMenuKey = typeof NODE_MENUS[number]['key'] | 'mine'

const ACTIVE: Record<string, NodeMenuKey> = {
  '/pages/node/index': 'overview',
  '/pages/node/blocks/index': 'blocks',
  '/pages/node/block/index': 'blocks',
  '/pages/node/txs/index': 'txs',
  '/pages/node/tx/index': 'txs',
  '/pages/node/account/index': 'account',
  '/pages/node/contracts/index': 'contracts',
  '/pages/node/contract/index': 'contracts',
  '/pages/node/transfer/index': 'transfer',
  '/pages/node/console/index': 'console',
  '/pages/node/mine/index': 'mine',
}

export function currentPath() {
  const pages = getCurrentPages()
  const route = String(pages[pages.length - 1]?.route || '')
  return route.startsWith('/') ? route : `/${route}`
}

export function activeKey(path = currentPath()): NodeMenuKey | '' {
  return ACTIVE[path] || ''
}

/**
 * 顶栏切换用 reLaunch。
 * 概览写在 pages.json 的 tabBar 占位里，redirectTo 打不开它。
 */
export function openMenu(path: string) {
  if (currentPath() === path)
    return
  uni.reLaunch({ url: path })
}

export function openBlock(q: string | number) {
  uni.navigateTo({ url: `/pages/node/block/index?q=${encodeURIComponent(String(q))}` })
}

export function openTx(q: string) {
  uni.navigateTo({ url: `/pages/node/tx/index?q=${encodeURIComponent(q)}` })
}

export function openAccount(q: string) {
  uni.navigateTo({ url: `/pages/node/account/index?q=${encodeURIComponent(q)}` })
}

export function openContract(q: string) {
  uni.navigateTo({ url: `/pages/node/contract/index?q=${encodeURIComponent(q)}` })
}
