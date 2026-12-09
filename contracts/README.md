# GC 合约层（TRC）

把 `D:\workspace\gc` 的 GCC 模式移植到 TRC：**币名 GC份额**、**股本池 GC股本**、**分红池 GC分润**。
业务规则仍以 `D:\workspace\gc\chain\docs\白皮书.md` 与 `执行.md` 为准；本目录只记移植后的接口与口径。

## 1. 合约清单

GC 合约的**唯一源码副本**在文档工程：`D:\workspace\modulepub.github.io\docs\blockchain\gc\contracts`。
本目录只保留编译/部署工具链，`compile.mjs` 默认从该目录读取源码（`GC_CONTRACT_SRC` 可覆盖），不再保留 `src/GC*.sol`。

TRC 不提供代理升级（白皮书 §4.6），所以这一套全部**部署即定稿**，没有 ERC1967、没有 `ProxyAdmin`、没有 `initialize`。

| 文件（文档工程） | 合约 | 职责 |
|---|---|---|
| `contracts/GCShare.sol` | `GCShare` | GC份额：TRC20，`name = "GC份额"`、`symbol = "GC"`、6 位、固定 2 亿枚，无增发；带 `snapshot` / `balanceOfAt` |
| `contracts/GCExchange.sol` | `GCExchange` | 无结算币核心：库存、GC股本、报价、`activate`、`contribute` |

> **GCUSDT 已删除**；旧全量 `GCExchange` 及其依赖的 `GCProjectCatalog/GCDocument/GCLedger` 不再保留、不再部署。
> 充值激活走 `GCExchange.activate`：直接从 GC 总库存按当前单价转出 GC份额，
> 同时按「转出数量 × 单价」冲入 `gcEquity`；单价增长策略 `_maybeRaiseQuote` 不变。
> 详细规格与贡献点规则见 `docs/blockchain/gc/README.md`。

## 2. 改名口径

| 原（GCC） | 现行（GC） |
|---|---|
| 币名 `GCC` / *General Consensus Coin* | **GC份额** |
| `symbol = "GCC"` | `symbol = "GC"` |
| `gcc` 变量、`IGccBalance` | `gcShare`、`IGCShare` |
| 股本池 `equityPool` | **GC股本**，字段 `gcEquity` |
| 分红池（可领取合计） | **GC分润**，池字段 `gcProfit`，单地址 `gcProfitOf` |
| `claimableUsdt` | `gcProfitOf` |
| `toEquity` / `toDividend` | `toGcEquity` / `toGcProfit` |

`GCExchange.proxy` 是**服务公司地址字段**，不是升级代理；`setProxy` 仍然直接 `revert("fixed")`。

## 3. 账本恒等式

任何一笔记账把下面任何一条做坏，都算实现错误：

```text
库存 + 对外债权 = 总供应（固定 200,000,000 × 1e6）        对外债权 = 流通 + 挂单 + 质押
合约 USDT = GC股本 + GC分润 + 担保价合计 + 买单锁定 + 未领取的创业赠送
GC分润 = Σ gcProfitOf[地址]
GC股本 ≥ 0
quote 初始 1e6，只升不降：backing = GC股本 × 1e6 / 对外债权，大于 quote 才改写
```

两个例外：本土结算 `settleNative` 只记账、不真的转 USDT（对账时要扣掉这笔「已领取完成的特殊借出」）；创业成功后 `ventureGiftUsdt` 留作未领取赠送，领完后才回零。

利润拆分：`contribute(P, start, end, projectId)` 恒为 `P/3 → GC股本`、`2P/3 → GC分润`（按「数量 × 重叠秒数」，担保价 > 0 的时段系数 2）；区间内无人有票权时，这 `2P/3` 也回 GC股本。`donateUsdtDividend` 不切 1/3。

## 4. 编译

```powershell
cd contracts
pnpm install        # 首次
pnpm build          # = node compile.mjs
```

`solc 0.8.26`，`optimizer runs 1`、`viaIR`、`evmVersion paris`。运行时代码必须 ≤ 24,576 字节，超了编译直接失败。

| 合约 | runtime 字节 | 余量 |
|---|---:|---:|
| `GCExchange` | 1,673 | 22,903 |
| `GCShare` | 2,183 | 22,393 |

## 5. 部署（TRC v4.4，无结算币）

先起 v4.4 节点（另一个窗口）：

```powershell
python devnode/server_v4.py      # http://127.0.0.1:8790
```

再部署：

```powershell
python contracts/deploy_v4.py --node http://127.0.0.1:8790 --key devnode/genesis-v4-key.json --out contracts/build/deployments-v4.json
```

顺序：`GC份额 → 兑换 → 全额转入兑换合约`，最后用 `/eth` 校验库存、GC份额余额、quote、GC股本/GC分润为 0。
**不部署 GCUSDT，不铸币、不授权、不转账任何第三方币。**
激活由平台创始 DID 调 `GCExchange.activate(to, gcAmount)`，按当前单价从库存转出并冲入股本。

源码唯一位置：`D:\workspace\modulepub.github.io\docs\blockchain\gc\contracts`。

## 6. 自检

- v4.4 部署后用 `/eth` 对账：`inventory`、GCShare 在兑换合约的余额、`quote`、`gcEquity/gcProfit`。
- 平台激活：创始 DID 调 `GCExchange.activate(to, gcAmount)`，校验库存减少、股本增加、用户 GC 余额增加。
- 旧 v1 的 `deploy.py` / `smoke_rpc.py` / `test_gc.py` 已删除；它们依赖 GCUSDT 与旧全量合约，不再适用。

## 7. TRC EVM 扩展

原 devnode 只有 M4 第一版，合约跑不起来。这次补了（`devnode/evm.py`）：

- 跨合约调用：`CALL` / `CALLCODE` / `DELEGATECALL` / `STATICCALL`，`CREATE` / `CREATE2`；
- 账户：`BALANCE` / `SELFBALANCE` / `EXTCODESIZE` / `EXTCODECOPY` / `EXTCODEHASH`，合约账户可持有原生 TRC；
- 区块：`TIMESTAMP` / `NUMBER` / `BLOCKHASH` / `GASLIMIT` / `BASEFEE` / `COINBASE`；
- 杂项：`SDIV` / `SMOD` / `ADDMOD` / `MULMOD` / `EXP` / `SIGNEXTEND` / `SELFDESTRUCT` / `INVALID`；
- 失败按帧回滚（journal），成功才落盘；日志随调用帧冒泡，回滚即丢弃。

gas（本实现的唯一来源）：每指令 1；内存 3/32 字节；`SSTORE`/`SLOAD` 100；`SHA3` 30 + 6/32 字节；`CALL` 族 700（带 value 再 +9,000，新建账户 +25,000）；`CREATE` 32,000；`LOG` 375 + 375 × topic + 8 × 字节；`SELFDESTRUCT` 5,000。

节点侧（`devnode/server.py`）：

- `CONTRACT_GAS = 3,000,000`（预付上限 = 3,000,000 × 6.9e14 ≈ 2,070 TRC，按实际执行扣费）；
- 合约交易 `amount` 必须为 0（与白皮书一致）；
- 区块时间 = 墙钟 + `clock_offset`，只增不减；开发用 `rpc advance_time {"seconds": N}` 推进，跑质押/投票。
- `/eth` 的 `eth_call`、`eth_getStorageAt`、`eth_getTransactionReceipt`（含 logs）已接到同一套 Host。

## 8. 已知边界

- **时间戳还没进区块头**：单节点用「墙钟 + 偏移」没问题；上多节点前必须把 timestamp 写进 header，否则各节点算出的 `state_root` 会不同。
- 合约交易不能附带原生 TRC（`amount` 必须 0）。新业务激活走 `activate`，不转账任何第三方币。
- 新 `GCExchange` 只有 `activate` 与 `contribute` 两个写入口，均仅 `proxy` 可调；没有 USDT、GCUSDT、买卖、质押、分润等旧函数。
- 旧全量合约/GCUSDT 已从源码删除；旧链上地址仍可能存在，但不在配置与业务路径里。

## 9. 安全

`devnode/genesis-key.json` 是本地创世私钥，**不能进仓库**。根目录 `.gitignore` 已忽略它；若历史提交里出现过，请换钥并清理历史。
