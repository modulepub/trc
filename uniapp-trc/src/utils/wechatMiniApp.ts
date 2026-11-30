/** 卿卿亲家微信小程序 AppId（与 manifest / env 一致） */
export const WECHAT_MINI_APP_ID = String(import.meta.env.VITE_WX_APPID || 'wxc4f4d16db05f185c').replace(/['"]/g, '').trim()
  || 'wxc4f4d16db05f185c'

/** 运行时 AppId（小程序内）优先，H5/App 等回退为固定小程序 AppId */
export function resolveWeChatMiniAppId(): string {
  try {
    const id = (uni.getAccountInfoSync as any)?.()?.miniProgram?.appId
    if (String(id ?? '').trim())
      return String(id).trim()
  }
  catch {}
  return WECHAT_MINI_APP_ID
}

/** 生成小程序码时传给后端的 env_version：develop | trial | release */
export function resolveWxMiniProgramEnvVersion(): 'develop' | 'trial' | 'release' {
  try {
    const env = (uni.getAccountInfoSync as any)?.()?.miniProgram?.envVersion
    if (env === 'develop' || env === 'trial' || env === 'release')
      return env
  }
  catch {}
  return 'develop'
}
