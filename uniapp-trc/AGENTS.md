# AGENTS.md - TRC 节点浏览器（uniapp-trc）

## 定位

TRC（时间长河共识）节点浏览器。工程从 `uniapp-template` 复制而来，只保留 uni-app 骨架，业务是节点浏览器。

首页是概览。菜单在顶部，「我的」固定在右上角。页面内容居中，窄屏改成卡片换行。同一套页面用于 H5、App 和小程序。

## 目录

```
src/layouts/node.vue          # 顶栏
src/pages/node/               # 浏览器页面、节点请求、钱包
```

| 路径 | 说明 |
|---|---|
| `/pages/node/index` | 概览 |
| `/pages/node/blocks/index` | 区块列表 |
| `/pages/node/txs/index` | 交易列表 |
| `/pages/node/account/index` | 账户查询 |
| `/pages/node/contracts/index` | 合约列表 |
| `/pages/node/transfer/index` | 转账 |
| `/pages/node/console/index` | 节点台（质押 / 加入 / 退出） |
| `/pages/node/mine/index` | 我的：钱包和节点地址 |
| `/pages/node/block/index?q=` | 区块详情 |
| `/pages/node/tx/index?q=` | 交易详情 |

## 命令

```bash
cd uniapp-trc
pnpm install
pnpm dev:h5          # http://localhost:9110
pnpm dev:mp          # 微信小程序
pnpm dev:app         # App
pnpm build:h5        # dist/build/h5
```

本地节点：`python ../blockchain-trc/devnode/server.py` → `http://127.0.0.1:8787`。

开发时页面在 9110。浏览器里的 `/rpc`、`/health`、`/eth` 由 Vite 转到 `VITE_TRC_NODE_BASE`（默认 `http://127.0.0.1:8787`）。H5 若由节点同源托管，则直接用当前域名。右上角「我的」里可以改节点，改完记在本地。App 和小程序按保存的节点地址直连。

## 约定

- 不走登录。链请求用 `uni.request`，不用中台的 `http()`。
- 列表用 `view`，不用 `<table>`。
- 钱包签名只在 H5 的 MetaMask 里做。App 和小程序只浏览数据。
- 页面用 `definePage({ layout: 'node' })`，不要写 `type: 'home'`。
- 顶栏切换用 `reLaunch`。概览占着 tabBar 占位（底栏已隐藏），`redirectTo` 打不开它。
- 发版前把 `VITE_WX_APPID` 换成这个小程序自己的 AppId。现在仍是模板占位。
