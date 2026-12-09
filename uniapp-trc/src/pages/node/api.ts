import type { NodeHealth } from '@/pages/node/model'
import { ref } from 'vue'

export const TRC_CHAIN_ID = 7001
export const TRC_CHAIN_HEX = '0x1b59'

const STORAGE_KEY = 'trc-node-base'

function envBase() {
  return String(import.meta.env.VITE_TRC_NODE_BASE || 'http://127.0.0.1:8787').replace(/\/+$/, '')
}

/** 开发服务和节点不同源；页面若由节点自己托管，则用当前域名 */
function implicitBase() {
  const fromEnv = envBase()
  // #ifdef H5
  if (typeof location !== 'undefined' && location.origin) {
    const devPort = String(import.meta.env.VITE_APP_PORT || '')
    if (location.port !== devPort)
      return location.origin.replace(/\/+$/, '')
  }
  // #endif
  return fromEnv
}

function readSavedBase() {
  try {
    const saved = uni.getStorageSync(STORAGE_KEY)
    if (typeof saved === 'string' && /^https?:\/\//i.test(saved.trim()))
      return saved.trim().replace(/\/+$/, '')
  }
  catch {
    /* 存储尚未就绪时用默认节点 */
  }
  return ''
}

export const nodeBase = ref(readSavedBase() || implicitBase())

function requestJson<T>(options: UniApp.RequestOptions) {
  return new Promise<T>((resolve, reject) => {
    uni.request({
      ...options,
      success(res) {
        const status = res.statusCode ?? 0
        if (status < 200 || status >= 300) {
          reject(new Error(`节点没有正常响应（${status}）`))
          return
        }
        resolve(res.data as T)
      },
      fail() {
        reject(new Error('连不上节点'))
      },
    })
  })
}

/** 开发服务和节点不同源时，走 Vite 代理，避免浏览器拦截 localhost */
function requestRoot() {
  // #ifdef H5
  if (typeof location !== 'undefined') {
    const devPort = String(import.meta.env.VITE_APP_PORT || '')
    if (location.port === devPort && nodeBase.value === envBase())
      return location.origin
  }
  // #endif
  return nodeBase.value
}

export function rpc<T>(method: string, params: Record<string, unknown> = {}) {
  return requestJson<T>({
    url: `${requestRoot()}/rpc`,
    method: 'POST',
    header: { 'Content-Type': 'application/json' },
    data: { method, params },
  })
}

/** 合约代码 / 源码 / artifact 的下载地址：直接指向节点，避免 H5 路由与下载路径混用 */
export function nodeAssetUrl(path: string) {
  const clean = path.startsWith('/') ? path : `/${path}`
  return `${nodeBase.value}${clean}`
}

export async function switchNode(url: string) {
  const base = url.trim().replace(/\/+$/, '')
  if (!/^https?:\/\//i.test(base))
    throw new Error('节点地址要以 http:// 或 https:// 开头')
  let healthUrl = `${base}/health`
  // #ifdef H5
  if (typeof location !== 'undefined' && location.port === String(import.meta.env.VITE_APP_PORT || '') && base === envBase())
    healthUrl = `${location.origin}/health`
  // #endif
  const health = await requestJson<NodeHealth>({
    url: healthUrl,
    method: 'GET',
  })
  if (Number(health.chain_id) !== TRC_CHAIN_ID)
    throw new Error('这不是 TRC 节点（chain_id 应为 7001）')
  nodeBase.value = base
  uni.setStorageSync(STORAGE_KEY, base)
}
