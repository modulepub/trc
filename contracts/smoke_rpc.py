"""真实 RPC 冒烟：用户钱包自己签名完成兑入。

前置：节点在跑，且已部署（contracts/build/deployments.json）。
用法：
    python contracts/smoke_rpc.py --node http://127.0.0.1:8787
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "devnode"))
sys.path.insert(0, HERE)

import abi  # noqa: E402
from deploy import Client, Deployer  # noqa: E402
from trc_sig import new_key  # noqa: E402

ONE = 10 ** 6
UNIT_TRC = 10 ** 18


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default=os.environ.get("TRC_NODE", "http://127.0.0.1:8787"))
    ap.add_argument("--deploy", default=os.path.join(HERE, "build", "deployments.json"))
    ap.add_argument("--key", default=os.path.join(ROOT, "devnode", "genesis-key.json"))
    args = ap.parse_args()

    d = json.load(open(args.deploy, encoding="utf-8"))
    gc, usdt, ex = d["GCShare"], d["GCUSDT"], d["GCExchange"]
    c = Client(args.node)
    if not c.health():
        sys.exit("节点不可达：%s" % args.node)

    node = Deployer(c, bytes.fromhex(json.load(open(args.key, encoding="utf-8"))["private_key"]))
    priv, addr_b, _ = new_key()
    addr = addr_b.hex()
    user = Deployer(c, priv)

    print("1. 给用户发 5,000 TRC（合约调用要预付 3,000,000 gas × 系数）")
    node.transfer(addr, 5_000 * UNIT_TRC)
    print("2. 铸 1,000 USDT 给用户")
    node.call(usdt, "mint(address,uint256)", ["address", "uint256"], [addr, 1_000 * ONE])

    print("3. 用户自己签名 approve + deposit（100 USDT）")
    user.call(usdt, "approve(address,uint256)", ["address", "uint256"], [ex, 100 * ONE])
    user.call(ex, "deposit(uint256)", ["uint256"], [100 * ONE])

    bal = user.read(gc, "balanceOf(address)", ["address"], [addr])
    inv = user.read(ex, "inventory()")
    eq = user.read(ex, "gcEquity()")
    ok = bal[0] == 100 * ONE and eq[0] == 100 * ONE
    print("  用户 GC份额 =", bal[0], "GC股本 =", eq[0], "库存 =", inv[0])
    print("\n", "RPC 冒烟通过" if ok else "RPC 冒烟不通过")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
