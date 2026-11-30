/// <reference types="vite/client" />
/// <reference types="vite-svg-loader" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'

  const component: DefineComponent<{}, {}, any>
  export default component
}

interface ImportMetaEnv {
  /** 网站标题，应用名称 */
  readonly VITE_APP_TITLE: string
  /** H5 入口 index.html 的初始标签标题（优先于 VITE_APP_TITLE） */
  readonly VITE_HTML_TITLE?: string
  /** 展示用版本号（与 manifest versionName 保持一致，小程序线上版优先用平台返回） */
  readonly VITE_APP_VERSION?: string
  /** 后台接口地址 */
  readonly VITE_SERVER_BASEURL: string
  /** H5是否需要代理 */
  readonly VITE_APP_PROXY_ENABLE: 'true' | 'false'
  /** H5是否需要代理，需要的话有个前缀 */
  readonly VITE_APP_PROXY_PREFIX: string
  /** 认证模式，'single' | 'double' ==> 单token | 双token */
  readonly VITE_AUTH_MODE: 'single' | 'double'
  /** 是否清除console */
  readonly VITE_DELETE_CONSOLE: string
  /** 应用首页路径（不含前导 /），如 pages/node/index */
  readonly VITE_APP_HOME_PATH?: string
  /** 本地开发端口 */
  readonly VITE_APP_PORT?: string
  /** TRC 节点根地址，例如 http://127.0.0.1:8787 */
  readonly VITE_TRC_NODE_BASE?: string
  // 更多环境变量...
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

declare const __VITE_APP_PROXY__: 'true' | 'false'
