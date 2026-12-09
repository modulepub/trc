# TRC 工程

时间长河共识算法（Time-River Consensus）的规范、参考实现与自检。

## 目录

    docs/            规范、规格、复盘、测试向量
    refimpl/         M0 参考实现、向量生成器、两套自检、第二实现
    devnode/         可运行的单节点（Python）：创世、转账执行、出块、合约 EVM、RPC
    contracts/       合约层：GC份额 / GC股本 / GC分润（GCC 模式移植），编译、部署、自检

## 文档

| 文件 | 地位 | 说明 |
|---|---|---|
| docs/共识算法/TRC-v4.4.md | **唯一规范来源** | 概念 + 实现规范 + 工程实现（v4.4，后量子 + DID；§8.8 迁移、§10.1 优化） |
| docs/共识算法/did-trc-method.md | 方法规范 | `did:trc` 语法、DID 文档、解析与安全（草案 0.1） |
| docs/节点浏览器测/TRC-M0-规格.md | 规范附件 | 编码规则、状态树、证明格式、十个测试向量 |
| docs/m0_vectors.json | 规范附件 | 十个测试向量，实现必须逐字节对上 |
| docs/节点浏览器测/TRC-复盘.md | 复盘 | v4.1 的问题清单、闭环记录与未办事项 |
| docs/节点浏览器测/TRC-文档复盘-2026-12.md | 复盘 | 文档合并、v4.4 后量子/DID、版本与发布过程 |
| docs/节点浏览器测/TRC-技术选型建议.md | 决策草案 | 合约语言与主体语言的两条建议 |
| docs/共识算法/TRC联盟链落地方案：许可准入·保证金质押·分层隐私（TRC-C, Time-River Consortium）.md | 方案 | 联盟链改造：准入、保证金、分层隐私（非规范，保留作参考） |
| contracts/README.md | 合约层 | GC份额 / GC股本 / GC分润 的口径、编译、部署、自检 |

冲突时以 `TRC-v4.4.md` 的**第二部分（实现规范）**为准。v4.2 的两份白皮书副本与《TRC-执行文档》已移入 `docs/archive/v4.2/`，仅作对照。

## 参考实现与自检

    refimpl/trc_m0.py                    Python 参考实现：编码 / 稀疏树 / 执行 / 增量树
    refimpl/gen_vectors.py               生成十个向量，写入 docs/m0_vectors.json
    refimpl/test_m0.py                   向量 + 证明，22 项
    refimpl/test_m0_4.py                 1000 块重放，20 项，并写检查点
    refimpl/m0_ref.mjs                   JavaScript 第二实现，8 项向量 + 10 个检查点
    refimpl/m0_replay_checkpoints.json   重放检查点：test_m0_4.py 的产物，m0_ref.mjs 的输入
    refimpl/pq_vectors.json             ML-DSA-65 + DID 向量 + OpenSSL 基准（v4.4）
    refimpl/ml_dsa.py                    ML-DSA-65（FIPS 204）：keygen / 确定性签名 / 验签
    refimpl/did_trc.py                   did:trc：id32 派生、base58btc、DID 文档与解析
    refimpl/trc_v4.py                    v4.4 规范编码：交易、区块头、签名域、状态叶
    refimpl/trc_v4_state.py              v4.4 状态机：DID 账户、0x09 公钥叶、转账与手续费
    refimpl/test_v4.py                   v4.4 自检，51 项

    python refimpl/gen_vectors.py    # 重新生成向量，结果应与已提交的一致
    python refimpl/test_m0.py        # 期望 22 PASS
    python refimpl/test_m0_4.py      # 期望 20 PASS
    node   refimpl/m0_ref.mjs        # 期望 8 + 10 PASS
    python refimpl/test_v4.py        # 期望 51 PASS（v4.4）

三个全绿，说明编码、状态树、执行三处没有分歧。

`refimpl/pq_vectors.json` 是 v4.4 的 ML-DSA-65/DID 向量，用纯 Python 参考实现生成（确定性签名）；`bench_openssl` 是 OpenSSL 4.1.1 的 C 基准（verify 43 µs），`bench_pure_python` 只作参考，不作 gas 依据。§7.9 的验签 400 gas 即按 C 基准回填；2 MB 块实际 240–310 笔，满块手续费约 240–310 TRC。

若 `python` 不在 PATH（Windows 常见，会落到 Microsoft Store 别名并返回 9009），用解释器全路径跑同一条命令。

**一条纪律**：向量是判据，代码不是。重新生成后 `docs/m0_vectors.json` 应当零差异；真出现差异，先怀疑实现，不要改向量。

## v4.4（DID + ML-DSA-65）

v4.4 是硬分叉：账户标识从 20 字节地址改成 `id32`/`did:trc`，签名从 secp256k1 改成 ML-DSA-65，区块 `version = 2`。参考层已按规范落地：

- `ml_dsa.py`：FIPS 204 ML-DSA-65，纯 Python。与 `refimpl/pq_vectors.json` **逐字节一致**——同一个 32 字节种子派生出同一个 1952 字节公钥，确定性签名（rnd = 0^32，ctx = `TRC-v1`）与向量完全相同；验签同时能验证向量与自签结果。
- `did_trc.py`：`id32 = SHA-256("TRC:DID:" ‖ pubkey)`、multibase base58btc、DID 文档、解析与错误码。
- `trc_v4.py`：交易/区块头规范编码、四个签名域、状态叶（0x01 / 0x09）与空根 `EMPTY[256]`。
- `trc_v4_state.py`：DID 账户状态机——首用携带公钥写 0x09 叶，之后可省略；nonce、余额、手续费（1,450 gas × 690,000,000,000,000）按 §7.9 执行。

字段宽度沿用 v1 冻结表（`TRC-M0-规格` §2.2）：`chain_id u32`、`nonce u64`、`amount u128`、`gas_limit u64`、`gas_price u64`、`data u32`；v4.4 只把地址换成带 u16 长度前缀的 DID。纯 Python 的 ML-DSA 只用于参考与自检（验签约 8 ms），生产节点应换 C 实现（OpenSSL 4.x，43 µs）。

还没做：多节点抽签与网络层。uniapp 浏览器前端（`uniapp-trc/`）已接 v4.4 节点（默认 `8790`），首页 Three.js 守护者只在 H5 加载，App / 小程序用 CSS 静态守护符文。**不做旧链迁移**：仓库里没有需要迁移的旧链，v4.4 直接按新链起（§8.8 的迁移桥不实现）。

## 本地节点

    devnode/server.py        可运行的单节点（Python）：创世、转账执行、出块、RPC
    devnode/evm.py           受限 EVM：跨合约调用、合约账户余额、按帧回滚
    devnode/trc_keccak.py    keccak256（EVM 地址与 EIP-191 验签共用）
    devnode/trc_sig.py       secp256k1 签名与地址派生（节点、部署、测试共用）
    devnode/fund.py          给指定地址打 TRC（用创世钥走 prepare → personal_sign → submit）

启动：

    python devnode/server.py          # 首次运行会在 devnode/ 生成 genesis-key.json
    # 健康检查 http://127.0.0.1:8787/health

给地址打币：`python devnode/fund.py <地址> <TRC>`

**本机若 `python` 返回 9009（Microsoft Store 占位符），换用可用的解释器全路径。** v4.4 节点自带 `devnode/run_v4.ps1` 会自动找。

RPC 是 JSON：`POST /rpc`，`{"method":"status"|"blocks"|"block"|"tx"|"txs"|"account"|"prepare"|"submit"|"check_sig"|"contracts"|"contract"|"time"|"advance_time"|"mine","params":{…}}`。
`advance_time` 只给开发用：推进合约区块时间，跑质押解锁与投票期限。

**创世私钥只落在本地 `devnode/genesis-key.json`（已加入 .gitignore）；它在早期提交里进过仓库，公开仓库前必须移除并轮换。**

Rust 版节点（`node/`）尚未入库；当前只有 Python devnode。

`devnode/` 是节点与 RPC；uni-app 浏览器前端在 `uniapp-trc/`。节点不再自带 HTML 浏览页。

## v4.4 节点（version = 2，端口 8790）

    devnode/chain_v4.py       v4.4 单节点链：创世、DID 交易、出块、状态根
    devnode/server_v4.py      HTTP：/health、POST /rpc、GET /did/{did}、合约代码下载
    devnode/run_v4.ps1        启动脚本：自动找一个可用的 Python 3（避开 Store 占位符）
    devnode/fund_v4.py        用验证者种子给 DID 打币；--new-wallet 生成钱包
    devnode/demo_contract_v4.py  部署并调用一个合约（可接 solc artifact），打印 gas 与存储
    devnode/test_v4_node.py   节点自检，92 项

```powershell
python devnode/server_v4.py                 # 127.0.0.1:8790，首次生成 genesis-v4-key.json / genesis-v4.json
# 若 python 返回 9009（Microsoft Store 占位符），用启动脚本，它会自己找解释器：
powershell -ExecutionPolicy Bypass -File devnode\run_v4.ps1
python devnode/fund_v4.py --new-wallet      # 输出 seed / 公钥 / DID
python devnode/fund_v4.py <did> 100         # 给 DID 打 100 TRC（自动出块）
python devnode/test_v4_node.py              # 期望 92 PASS
python devnode/test_evm.py                  # EVM 指令/预编译自检，期望 26 PASS
python devnode/demo_contract_v4.py          # 部署/调用内置 SSTORE 合约
python devnode/demo_contract_v4.py --artifact build/Counter.json   # solc 编的合约
```

浏览器前端是 `uniapp-trc/`（uni-app + Vue 3）：`cd uniapp-trc && pnpm dev:h5` → <http://127.0.0.1:9110>，默认连 `http://127.0.0.1:8790`。首页是「时间长河守护者」Three.js 首屏（仅 H5，App / 小程序用 CSS 静态守护符文），下方是实时概览；顶栏有文档与 Git 入口，首页「白皮书」直接跳到 module.pub 的《时间长河共识算法》白皮书章节（`/blockchain/trc/#第二部分-白皮书-time-river-consensus`）；合约页显示经过运行时核对的根名字，未登记合约默认折叠，并支持下载 runtime / 源码 / artifact。节点 `8790` 只提供 `/rpc`、`/health`、`/did/{did}` 与 `/contract/{did}/code|source|artifact`，`GET /` 返回 404。

- RPC：`status`、`blocks`、`block`、`tx`、`txs`、`account`、`did`、`params`、`validators`、`check_sig`、`contracts`、`contract`、`prepare`、`submit`、`mine`；`account` 的 `q` 收 DID 或 id32，返回余额、nonce、公钥与交易历史；`blocks` / `txs` 支持 `limit` + `offset` 分页并返回 `total`。
- `GET /did/{did}` 返回 `application/did+ld+json`；公钥只在首笔交易后写入 0x09 叶，之前解析为 `notFound`。
- `GET /contract/{did}/code` 下载 runtime 原始字节；`/source` 下载 Solidity 源码（仅 build 产物可核对时）；`/artifact` 下载 ABI、bytecode、runtime 与 immutableReferences 的 JSON。
- 创世表落在 `genesis-v4.json`：`alloc`、`validators`、`params`（`crypto_suite` / `did_method` / 费率 / 上限）与 `genesis_hash`，由 `params` RPC 原样返回。
- 节点以 slot 0 背书者身份给交易补 `guardian_sig`，手续费记给出块验证者；空 mempool 不出块。
- 状态落 `devnode/chain-v4.json`，验证者种子落 `devnode/genesis-v4-key.json`，创世表落 `devnode/genesis-v4.json`，三者都在 `.gitignore` 里。

### 合约能力（§4.11）

`devnode/chain_v4.py` 把 `devnode/evm.py` 的受限 EVM 接到 DID 账户上：

- 合约 DID：`contract_id32 = SHA-256("TRC:CONTRACT:" ‖ deployer_id32 ‖ nonce)`，`contract_did` 按 §3.9 生成；交易 `to_did` 等于它且尚无代码即部署，data 为初始化字节码（构造函数返回值即运行时代码）。
- EVM 别名：`evm_alias = SHA-256("TRC:EVM:" ‖ did)[-20:]`，只用于 `msg.sender`、日志与 EVM 存储，不是链上账户。
- 状态：运行时代码哈希写进 0x01 账户叶的 `code_hash`，合约存储写 0x02 叶（`id32 ‖ slot32`），所以 `state_root` 覆盖合约状态。
- 计费：部署 `64,000 + gas`、调用 `21,000 + gas`，手续费 = `gas_used × 690,000,000,000,000`；revert 不写状态，但 gas 照扣、nonce 照增。
- 限制：`ecrecover` 禁用（返回 0）；`PQVERIFY` 已实现；EVM 内 `CREATE`/`CREATE2` 支持；**链上**合约名称登记（0x08）仍未做，uniapp 合约页的根名字来自本地 build 产物与部署记录的运行时核对，不是共识层名称索引；bn256（0x06–0x08）与 KZG（0x0A）预编译未实现。
- 合约浏览：列表按 runtime（忽略 immutable 槽位与编译器 metadata）与 `contracts/build/*.json` 逐字节核对，展示 artifact 的 `contractName`；未核对上的合约标记为未登记，默认折叠、不借用名字。列表与详情都可下载 runtime `.bin`，详情还可下载 `.sol` 源码与 artifact `.json`（含 ABI、bytecode、immutableReferences）。
- 指令集：EVM Shanghai + Cancun 常用集合（含 `PUSH0`、`TLOAD`/`TSTORE`、`MCOPY`、`BLOBHASH`/`BLOBBASEFEE`），CALL / CALLCODE / DELEGATECALL / STATICCALL / CREATE / CREATE2 / SELFDESTRUCT / LOG0–4 齐全；预编译 0x01–0x05、0x09 与 0x100（PQVERIFY）。
- gas 口径：沿用 TRC 自己的计数（见 `devnode/evm.py` 顶部），不是以太坊黄皮书 gas 表；`ecrecover` 按 §3.9 禁用。
- 验证是真的：`demo_contract_v4.py --artifact` 可以部署 solc 0.8.26 编译出来的 Counter，`set(7)` / `add(5)` 后存储槽从 7 变 12；`test_v4_node.py` 的 V19 还会重算 `state_root`、`block_hash`、`code_hash` 与交易签名，确认头里提交的是真实状态。


## 合约层（GC 模式）

`contracts/` 把 `D:\workspace\gc` 的 GCC 模式移植到 TRC，业务规则仍以 `gc/chain/docs/白皮书.md` 为准。改名口径：

- 币名 **GC份额**（`name = "GC份额"`、`symbol = "GC"`、6 位、固定 2 亿枚，无增发）；
- 股本池 **GC股本**（`GCExchange.gcEquity`）；
- 分红池 **GC分润**（`GCExchange.gcProfit`，单地址可领取 `gcProfitOf`）。

TRC 不提供代理升级，所以这一套**部署即定稿**：没有 ERC1967、没有 `initialize`。合约清单与完整口径见 [contracts/README.md](contracts/README.md)。

```powershell
cd contracts
pnpm install              # 首次
pnpm build                # solc 0.8.26 / runs 1 / viaIR / paris，runtime ≤ 24576 字节

cd ..
python devnode/server.py  # 另一个窗口
python contracts/deploy.py        # 部署 + 上线对账
python contracts/smoke_rpc.py     # 普通用户钱包自己签名兑入

python devnode/test_evm.py        # EVM 指令集自检（14 项）
python contracts/test_gc.py       # 四期业务自检（54 项）
```

四期：p1 资产与分润、p2 担保与借用投票、p3 破产清算、p4 创业成功/终止服务公司/积分。

## 生产文件与临时文件

- **进仓库**：`docs/`、`refimpl/`、`devnode/`、`contracts/`、本 README。
- **不进仓库**：创世私钥、截图、一次性脚本、日志。临时内容统一放 `D:\temp\qingqing\`。
- **判据**：删掉它，别人还能不能重建结论？不能，就是生产。

## 当前进度

- M0：编码与状态树冻结，向量已定，参考实现与三套自检可复现（22 / 20 / 8+10）。
- v4.4：签名改 ML-DSA-65，账户标识改 `did:trc`（DID）；新增 §3.9 示例、§8.8 迁移、§10.1 优化；网络层规范保留在 §4.13 / §E2.4。参考层、单节点 RPC 与受限 EVM 合约已实现（`test_v4.py` 51 项、`test_v4_node.py` 92 项、`test_evm.py` 26 项全绿，ML-DSA-65 逐字节对上 `pq_vectors.json`）；v4.4 是新链，不做迁移。
- M1-lite：单节点可跑（创世、转账、出块、RPC）；抽签仍按 N=1 退化；网络层实现未开始。
- M4-lite：合约层落地。devnode EVM 补上跨合约调用、合约账户余额、区块时间与回滚；GC 合约（GC份额 / GC股本 / GC分润）编译、部署、对账、四期自检与 RPC 冒烟全绿。
- 未做：多节点抽签、网络层实现、把区块时间写进区块头、证明确认界面；v4.4 合约侧只剩链上 0x08 名称索引；`uniapp-trc` 已有首页 3D 守护、合约根名字与代码下载。
- M1 起：待启动。前置决策见 v4.4 §12。
