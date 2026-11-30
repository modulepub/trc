/** 内嵌 H5 与宿主（uni-app web-view / iframe 父页）约定的消息源标识 */
export const EMBEDDED_H5_MSG_SOURCE = 'tg-matchmaker-embedded-h5'

export type EmbeddedH5HostAction = 'exitToMeTab' | 'syncAccessToken'

export interface EmbeddedH5HostPayload {
  source: typeof EMBEDDED_H5_MSG_SOURCE
  action: EmbeddedH5HostAction
  url?: string
  accessToken?: string
  accessTokenExpire?: number
}

export function buildExitToMeTabPayload(tabPath: string): EmbeddedH5HostPayload {
  return {
    source: EMBEDDED_H5_MSG_SOURCE,
    action: 'exitToMeTab',
    url: tabPath.startsWith('/') ? tabPath : `/${tabPath}`,
  }
}

export function isEmbeddedInFrame(): boolean {
  try {
    return typeof window !== 'undefined' && window.self !== window.top
  }
  catch {
    return true
  }
}

function postToWindowTarget(target: Window, payload: EmbeddedH5HostPayload): boolean {
  try {
    target.postMessage(payload, '*')
    return true
  }
  catch {
    return false
  }
}

/** 通知宿主关闭 web-view 并跳转「我的」Tab（浏览器 H5 iframe / uni-app H5 web-view） */
export function notifyHostExitToMeTab(tabPath: string): boolean {
  const payload = buildExitToMeTabPayload(tabPath)
  let sent = false
  if (typeof window !== 'undefined') {
    if (window.parent && window.parent !== window)
      sent = postToWindowTarget(window.parent, payload) || sent
    if (window.top && window.top !== window)
      sent = postToWindowTarget(window.top, payload) || sent
  }
  return sent
}

/** 通过 uni.webview SDK 向宿主发消息（需已加载 jweixin / uni.webview.js） */
export function tryUniWebViewPostMessage(tabPath: string): boolean {
  const payload = buildExitToMeTabPayload(tabPath)
  const uniGlobal = (window as unknown as {
    uni?: {
      webView?: { postMessage?: (opts: { data: EmbeddedH5HostPayload }) => void }
      postMessage?: (opts: { data: EmbeddedH5HostPayload }) => void
    }
  }).uni
  const data = payload
  try {
    if (typeof uniGlobal?.webView?.postMessage === 'function') {
      uniGlobal.webView.postMessage({ data })
      return true
    }
    if (typeof uniGlobal?.postMessage === 'function') {
      uniGlobal.postMessage({ data })
      return true
    }
  }
  catch {
    /* empty */
  }
  return false
}

function postEmbeddedPayload(payload: EmbeddedH5HostPayload): boolean {
  let sent = false
  if (typeof window !== 'undefined') {
    if (window.parent && window.parent !== window)
      sent = postToWindowTarget(window.parent, payload) || sent
    if (window.top && window.top !== window)
      sent = postToWindowTarget(window.top, payload) || sent
  }
  return sent
}

function tryUniWebViewPostEmbeddedPayload(payload: EmbeddedH5HostPayload): boolean {
  const uniGlobal = (window as unknown as {
    uni?: {
      webView?: { postMessage?: (opts: { data: EmbeddedH5HostPayload }) => void }
      postMessage?: (opts: { data: EmbeddedH5HostPayload }) => void
    }
  }).uni
  const data = payload
  try {
    if (typeof uniGlobal?.webView?.postMessage === 'function') {
      uniGlobal.webView.postMessage({ data })
      return true
    }
    if (typeof uniGlobal?.postMessage === 'function') {
      uniGlobal.postMessage({ data })
      return true
    }
  }
  catch {
    /* empty */
  }
  return false
}

/** 通知宿主同步登录 token（账号切换后小程序宿主需更新会话） */
export function notifyHostSyncAccessToken(tokenPayload: {
  accessToken: string
  accessTokenExpire?: number
}): boolean {
  const accessToken = String(tokenPayload.accessToken ?? '').trim()
  if (!accessToken)
    return false
  const payload: EmbeddedH5HostPayload = {
    source: EMBEDDED_H5_MSG_SOURCE,
    action: 'syncAccessToken',
    accessToken,
    accessTokenExpire: tokenPayload.accessTokenExpire,
  }
  let sent = tryUniWebViewPostEmbeddedPayload(payload) || postEmbeddedPayload(payload)
  try {
    const wxMp = (window as unknown as {
      wx?: { miniProgram?: { postMessage?: (opts: { data: EmbeddedH5HostPayload }) => void } }
    }).wx?.miniProgram
    if (typeof wxMp?.postMessage === 'function') {
      wxMp.postMessage({ data: payload })
      sent = true
    }
  }
  catch {
    /* empty */
  }
  return sent
}
