import { reactive } from 'vue'
import { nodeBase, TRC_CHAIN_HEX } from '@/pages/node/api'

type EthereumProvider = {
  request: (args: { method: string, params?: unknown }) => Promise<any>
  on?: (event: string, listener: (...args: any[]) => void) => void
  isMetaMask?: boolean
  isOkxWallet?: boolean
  isBraveWallet?: boolean
  isTronLink?: boolean
  isTronWeb?: boolean
  _metamask?: unknown
  providers?: EthereumProvider[]
}

type AnnouncedProvider = {
  info: { uuid?: string, name?: string, rdns?: string }
  provider: EthereumProvider
}

export const wallet = reactive({
  provider: null as EthereumProvider | null,
  address: '',
  chainId: '',
})

/** 浏览器里才能调 MetaMask；App 和小程序只浏览链上数据 */
export let walletOnThisDevice = false
// #ifdef H5
walletOnThisDevice = true
// #endif

const announced: AnnouncedProvider[] = []

function chainParams() {
  const base = nodeBase.value || 'http://127.0.0.1:8787'
  let rpc = `${base}/eth`
  let explorer = base
  // #ifdef H5
  if (typeof location !== 'undefined' && location.origin) {
    explorer = location.origin
    const defaultBase = String(import.meta.env.VITE_TRC_NODE_BASE || 'http://127.0.0.1:8787').replace(/\/+$/, '')
    const selected = base.replace(/\/+$/, '')
    const pageOrigin = location.origin.replace(/\/+$/, '')
    // 默认节点和页面同源时走当前地址：开发服务会把 /eth 代理过去，MetaMask 才能连上。
    if (selected === defaultBase || selected === pageOrigin)
      rpc = `${location.origin}/eth`
  }
  // #endif
  return {
    chainId: TRC_CHAIN_HEX,
    chainName: 'TRC',
    nativeCurrency: { name: 'TRC', symbol: 'TRC', decimals: 18 },
    rpcUrls: [rpc],
    blockExplorerUrls: [explorer],
  }
}

export function hasWalletProvider() {
  return !!pickProvider()
}

/** TronLink 没装 MetaMask 时会占住 window.ethereum，并把 isMetaMask 设成 true。这个标记不能拿来认 MetaMask。 */
function isTronLike(provider: any) {
  try {
    if (!provider)
      return false
    if (provider.isTronLink || provider.isTronWeb)
      return true
    // #ifdef H5
    const host = window as any
    const tron = host.tronLink
    if (tron && (tron === provider || tron.provider === provider || tron.ethereum === provider))
      return true
    if (host.tronWeb && host.tronWeb === provider)
      return true
    // #endif
    return false
  }
  catch {
    return false
  }
}

function isRealMetaMask(provider: EthereumProvider | null | undefined) {
  if (!provider || isTronLike(provider))
    return false
  if (provider.isOkxWallet || provider.isBraveWallet)
    return false
  const api = provider._metamask as { isUnlocked?: unknown } | undefined
  // Chrome / Edge 上的 MetaMask 带 _metamask.isUnlocked。TronLink 只会把 isMetaMask 改成 true。
  return provider.isMetaMask === true && typeof api?.isUnlocked === 'function'
}

function tronDetected() {
  // #ifdef H5
  const host = window as any
  return !!(host.tronLink || host.tronWeb || isTronLike(host.ethereum))
  // #endif
  return false
}

function pickProvider() {
  // #ifdef H5
  const announcedMetaMask = announced.find((item) => {
    return String(item.info.rdns || '').toLowerCase() === 'io.metamask' && isRealMetaMask(item.provider)
  })
  if (announcedMetaMask)
    return announcedMetaMask.provider
  const ethereum = (window as any).ethereum as EthereumProvider | undefined
  const list = ethereum && Array.isArray(ethereum.providers) ? ethereum.providers : []
  return list.find(item => isRealMetaMask(item)) || (isRealMetaMask(ethereum) ? ethereum : null)
  // #endif
  return null
}

function metamaskInstallUrl() {
  const ua = navigator.userAgent || ''
  if (/Edg\//.test(ua))
    return 'https://microsoftedge.microsoft.com/addons/detail/metamask/ejbalbakoplchlghecdalmeeeajnimhm'
  return 'https://chromewebstore.google.com/detail/metamask/nkbihfbeogaeaoehlefnkodbefgpgknn'
}

function bindProvider(provider: EthereumProvider) {
  const marked = provider as EthereumProvider & { __trcBound?: boolean }
  if (marked.__trcBound || !marked.on)
    return
  marked.__trcBound = true
  marked.on('accountsChanged', (accounts: string[]) => {
    wallet.address = accounts?.[0] || ''
    if (!wallet.address) {
      wallet.provider = null
      wallet.chainId = ''
    }
  })
  marked.on('chainChanged', (chainId: string) => {
    wallet.chainId = String(chainId || '')
  })
}

async function ensureChain(provider: EthereumProvider) {
  const want = TRC_CHAIN_HEX.toLowerCase()
  try {
    const current = await provider.request({ method: 'eth_chainId' })
    if (current && String(current).toLowerCase() === want)
      return
  }
  catch {
    /* 读不到链时继续尝试切换 */
  }
  try {
    await provider.request({
      method: 'wallet_switchEthereumChain',
      params: [{ chainId: TRC_CHAIN_HEX }],
    })
  }
  catch (error: any) {
    const code = error?.code || error?.data?.originalError?.code
    const message = String(error?.message || error)
    if (code === 4902 || /Unrecognized|not added|未添加/i.test(message)) {
      await provider.request({ method: 'wallet_addEthereumChain', params: [chainParams()] })
      await provider.request({
        method: 'wallet_switchEthereumChain',
        params: [{ chainId: TRC_CHAIN_HEX }],
      })
      return
    }
    throw error
  }
}

function applyAccount(provider: EthereumProvider, address: string) {
  wallet.provider = provider
  wallet.address = address
  bindProvider(provider)
}

export async function connectWallet() {
  if (!walletOnThisDevice) {
    uni.showModal({
      title: '当前端不能连接钱包',
      content: '转账和节点签名需要浏览器里的 MetaMask。App 和小程序可以查看区块、交易和账户。',
      showCancel: false,
    })
    return
  }
  // #ifdef H5
  const provider = pickProvider()
  if (!provider) {
    const tron = tronDetected()
    uni.showModal({
      title: '没有找到 MetaMask',
      content: tron
        ? '检测到 TronLink。它不能连接 TRC，页面不会调用它。请在 Chrome 或 Edge 安装 MetaMask。'
        : '请在 Chrome 或 Edge 安装 MetaMask。本页只接受 MetaMask 签名。',
      confirmText: '去安装',
      success(res) {
        if (res.confirm)
          window.open(metamaskInstallUrl(), '_blank', 'noopener')
      },
    })
    return
  }
  let accounts: string[] | null = null
  try {
    accounts = await provider.request({ method: 'eth_requestAccounts' })
  }
  catch (error: any) {
    const message = error?.code === 4001 ? '你取消了钱包授权' : `钱包没有完成授权：${error?.message || error}`
    uni.showToast({ title: message, icon: 'none' })
    return
  }
  if (!accounts?.[0]) {
    wallet.provider = null
    wallet.address = ''
    wallet.chainId = ''
    uni.showToast({ title: 'MetaMask 没有返回账户', icon: 'none' })
    return
  }
  applyAccount(provider, accounts[0])
  try {
    await ensureChain(provider)
  }
  catch (error: any) {
    uni.showToast({ title: `切换到 TRC 失败：${error?.message || error}`, icon: 'none' })
  }
  try {
    wallet.chainId = String(await provider.request({ method: 'eth_chainId' }) || '')
  }
  catch {
    /* 链号读不到不影响签名 */
  }
  // #endif
}

export async function disconnectWallet() {
  const provider = wallet.provider
  if (provider) {
    try {
      await provider.request({
        method: 'wallet_revokePermissions',
        params: [{ eth_accounts: {} }],
      })
    }
    catch {
      /* 有的钱包没有撤销接口，本地照样断开 */
    }
  }
  wallet.provider = null
  wallet.address = ''
  wallet.chainId = ''
}

export async function walletSign(message: string) {
  const provider = wallet.provider
  if (!provider || !wallet.address)
    throw new Error('先连接钱包')
  await ensureChain(provider)
  try {
    const accounts = await provider.request({ method: 'eth_requestAccounts' })
    if (accounts?.[0])
      wallet.address = accounts[0]
  }
  catch {
    throw new Error('钱包还没有授权本页')
  }
  try {
    return await provider.request({
      method: 'personal_sign',
      params: [message, wallet.address],
    })
  }
  catch (error: any) {
    const text = String(error?.message || error)
    if (error?.code === 4100 || /authorized/i.test(text)) {
      await provider.request({
        method: 'wallet_requestPermissions',
        params: [{ eth_accounts: {} }],
      })
      return provider.request({
        method: 'personal_sign',
        params: [message, wallet.address],
      })
    }
    throw error
  }
}

export async function autoConnect() {
  if (!walletOnThisDevice)
    return
  // #ifdef H5
  const provider = pickProvider()
  if (!provider)
    return
  try {
    const accounts = await provider.request({ method: 'eth_accounts' })
    if (!accounts?.[0])
      return
    applyAccount(provider, accounts[0])
    try {
      wallet.chainId = String(await provider.request({ method: 'eth_chainId' }) || '')
    }
    catch {
      /* 忽略 */
    }
  }
  catch {
    /* 没有已授权账户 */
  }
  // #endif
}

// #ifdef H5
if (typeof window !== 'undefined') {
  window.addEventListener('eip6963:announceProvider', ((event: CustomEvent) => {
    const detail = event.detail as AnnouncedProvider
    if (!announced.some(item => item.info.uuid === detail.info.uuid))
      announced.push(detail)
  }) as EventListener)
  window.dispatchEvent(new Event('eip6963:requestProvider'))
}
// #endif
