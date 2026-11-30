# TRC 工程

时间长河共识算法（Time-River Consensus）的规范、参考实现与自检。

## 目录

    docs/       规范、规格、执行文档、复盘、测试向量
    refimpl/    M0 参考实现、向量生成器、两套自检、第二实现

## 文档

| 文件 | 地位 | 说明 |
|---|---|---|
| docs/WEB3核心技术的一种实现：时间长河共识算法（TRC, Time-River Consensus）.md | **唯一规范来源** | 讲解稿 + 白皮书 + §12 决策记录 |
| docs/TRC-M0-规格.md | 规范附件 | 编码规则、状态树、证明格式、十个测试向量 |
| docs/TRC-执行文档.md | 执行 | 分层、选型判据、里程碑、风险；规范性内容一律指向白皮书 |
| docs/TRC-技术选型建议.md | 决策草案 | 合约语言与主体语言的两条建议 |
| docs/TRC-复盘.md | 复盘 | v4.1 的问题清单、闭环记录与未办事项 |
| docs/m0_vectors.json | 规范附件 | 十个测试向量，实现必须逐字节对上 |

冲突时以白皮书为准。执行文档不重复定义规则。

## 参考实现与自检

    refimpl/trc_m0.py                    Python 参考实现：编码 / 稀疏树 / 执行 / 增量树
    refimpl/gen_vectors.py               生成十个向量，写入 docs/m0_vectors.json
    refimpl/test_m0.py                   向量 + 证明，22 项
    refimpl/test_m0_4.py                 1000 块重放，20 项，并写检查点
    refimpl/m0_ref.mjs                   JavaScript 第二实现，8 项向量 + 10 个检查点
    refimpl/m0_replay_checkpoints.json   重放检查点：test_m0_4.py 的产物，m0_ref.mjs 的输入

    python refimpl/gen_vectors.py    # 重新生成向量，结果应与已提交的一致
    python refimpl/test_m0.py        # 期望 22 PASS
    python refimpl/test_m0_4.py      # 期望 20 PASS
    node   refimpl/m0_ref.mjs        # 期望 8 + 10 PASS

三个全绿，说明编码、状态树、执行三处没有分歧。

若 `python` 不在 PATH（Windows 常见，会落到 Microsoft Store 别名并返回 9009），用解释器全路径跑同一条命令。

**一条纪律**：向量是判据，代码不是。重新生成后 `docs/m0_vectors.json` 应当零差异；真出现差异，先怀疑实现，不要改向量。

## 本地节点

    devnode/server.py        可运行的单节点（Python）：创世、转账执行、出块、RPC
    devnode/fund.py          给指定地址打 TRC（用创世钥走 prepare → personal_sign → submit）
    node/                    Rust 版节点源码（同规则，本机暂不能编译，见下）
    node/src/ui.html         浏览与节点台界面（两个节点共用这一份）

启动：

    python devnode/server.py          # 首次运行会在 devnode/ 生成 genesis-key.json
    # 健康检查 http://127.0.0.1:8787/health

给地址打币：`python devnode/fund.py <地址> <TRC>`

RPC 是 JSON：`POST /rpc`，`{"method":"status"|"blocks"|"block"|"tx"|"txs"|"account"|"send"|"mine","params":{…}}`。

**创世私钥只落在本地文件里，已加入 .gitignore，不会入库。**

本目录只放区块链源码。前端不放在这里。

## 生产文件与临时文件

- **进仓库**：`docs/`、`refimpl/`、`devnode/`、`contracts/`、本 README。
- **不进仓库**：创世私钥、截图、一次性脚本、日志。临时内容统一放 `D:\temp\qingqing\`。
- **判据**：删掉它，别人还能不能重建结论？不能，就是生产。

## 当前进度

- M0：编码与状态树冻结，向量已定，参考实现与三套自检可复现（22 / 20 / 8+10）。
- M1-lite：单节点可跑（创世、转账、出块、RPC）；抽签仍按 N=1 退化，未写多节点抽签与网络层。
- 未做：多节点抽签、gossip 与消息格式、合约层（M4）、证明确认界面。
- M1 起：待启动。前置决策见白皮书 §12。
