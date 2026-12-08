# GC 合约层（TRC）

把 `D:\workspace\gc` 的 GCC 模式移植到 TRC：**币名 GC份额**、**股本池 GC股本**、**分红池 GC分润**。
业务规则仍以 `D:\workspace\gc\chain\docs\白皮书.md` 与 `执行.md` 为准；本目录只记移植后的接口与口径。

## 1. 合约清单

TRC 不提供代理升级（白皮书 §4.6），所以这一套全部**部署即定稿**，没有 ERC1967、没有 `ProxyAdmin`、没有 `initialize`。

| 文件 | 合约 | 职责 |
|---|---|---|
| `src/GCShare.sol` | `GCShare` | GC份额：TRC20，`name = "GC份额"`、`symbol = "GC"`、6 位、固定 2 亿枚，无增发；带 `snapshot` / `balanceOfAt` |
| `src/GCUSDT.sol` | `GCUSDT` | 本地结算币（6 位）。生产直接换成链上 USDT 地址 |
| `src/GCExchange.sol` | `GCExchange` | 唯一资金合约：库存、GC股本、GC分润、报价、公价买卖队列、质押、担保、四类投票 |
| `src/GCProjectCatalog.sol` | `GCProjectCatalog` | 六语言项目目录，只登记「这笔质押选了哪个项目」 |
| `src/GCDocument.sol` | `GCDocument` | 投票正文 hash 与事件，正文不进合约存储 |
| `src/GCLedger.sol` | `GCLedger` | 创业成功后的积分，1 积分锚定 1 克黄金 |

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
| `GCExchange` | 23,372 | 1,204 |
| `GCProjectCatalog` | 6,984 | 17,592 |
| `GCLedger` | 2,873 | 21,703 |
| `GCDocument` | 2,290 | 22,286 |
| `GCShare` | 2,183 | 22,393 |
| `GCUSDT` | 1,874 | 22,702 |

## 5. 部署

先起节点（另一个窗口）：

```powershell
python devnode/server.py          # http://127.0.0.1:8787
```

再部署（默认用 `devnode/genesis-key.json` 的创世钥；本地专用）：

```powershell
python contracts/deploy.py
# 指定节点 / 私钥 / 输出
python contracts/deploy.py --node http://127.0.0.1:8787 --key devnode/genesis-key.json --out contracts/build/deployments.json
```

顺序：`GC份额 → 结算币 → 兑换 → 目录 → 投票文档 → 积分 → 全额转入兑换合约 → 绑定结算币`，最后打印并校验对账项（库存、GC份额余额、quote、结算币 exchange、proxy、GC股本/GC分润为 0）。

RPC 冒烟（普通用户钱包自己签名兑入）：

```powershell
python contracts/smoke_rpc.py
```

## 6. 自检

```powershell
python devnode/test_evm.py       # EVM 指令集：部署、存储、调用、回滚、value 回滚、地址派生（14 项）
python contracts/test_gc.py      # 四期业务自检（54 项，各期独立链）
python contracts/test_gc.py p1   # 只跑某一期：p1 / p2 / p3 / p4
```

- **p1** 资产与分润：兑入、兑出、公价队列、部分兑付、手续费地板、质押、contribute 1/3 + 2/3、领取、账本恒等式。
- **p2** 担保与借用投票：一年质押准入、担保价、系数 2、借用投票通过/否决。
- **p3** 破产清算：满一年公价卖单、非质押人不能发起、担保价并入 GC股本、解除担保身份。
- **p4** 创业成功、终止服务公司、积分：GC股本 ≥ 2 亿、按冻结持有量赠送、清退并退担保价、积分折算与转账、proxy 清空。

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
- 合约交易不能附带原生 TRC（`amount` 必须 0）。GC 合约本身不需要原生转账，USDT 走 `GCUSDT` 的账本。
- `GCExchange` 的循环接口（`votingStake`、`contribute`、`_fillPublicOrders`）随仓位数线性增长；生产要限制单地址仓位数或加索引。
- `GCUSDT.transfer` 到兑换合约会回调 `onUsdtReceived`（按公价换 GC份额）；`transferFrom` 不回调，避免捐赠/挂单被误当成兑入。
- 本地结算 `settleNative` 只改账本、不真的转 USDT，因此对账恒等式要排除这笔「已领取完成的特殊借出」。

## 9. 安全

`devnode/genesis-key.json` 是本地创世私钥，**不能进仓库**。根目录 `.gitignore` 已忽略它；若历史提交里出现过，请换钥并清理历史。
