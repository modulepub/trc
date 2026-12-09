"""给 v4.4 开发节点上的 DID 打币（用验证者种子签一笔转账）。

    python devnode/fund_v4.py --new-wallet          # 打印一个新的 seed / 公钥 / DID
    python devnode/fund_v4.py <did> 100             # 给该 DID 打 100 TRC
    python devnode/fund_v4.py <did> 100 --node http://127.0.0.1:8790

节点需要先跑起来：`python devnode/server_v4.py`。
验证者种子从 --data-dir（默认 devnode/）的 genesis-v4-key.json 读取。
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "refimpl"))

import did_trc
import ml_dsa
import trc_v4 as v4

S = 10 ** 18
CTX = b"TRC-v1"


def rpc(node: str, method: str, params: dict = None) -> dict:
    body = json.dumps({"method": method, "params": params or {}}).encode()
    req = urllib.request.Request(node.rstrip("/") + "/rpc", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def load_validator_seed(data_dir: str) -> bytes:
    path = os.path.join(data_dir, "genesis-v4-key.json")
    if not os.path.exists(path):
        raise SystemExit(f"没有验证者种子：{path}（先启动一次 server_v4.py）")
    return bytes.fromhex(json.load(open(path, encoding="utf-8"))["seed"])


def main():
    ap = argparse.ArgumentParser(description="TRC v4.4 打币 / 生成钱包")
    ap.add_argument("did", nargs="?", help="目标 DID（did:trc:z…）")
    ap.add_argument("amount", nargs="?", help="金额，单位 TRC")
    ap.add_argument("--node", default="http://127.0.0.1:8790")
    ap.add_argument("--data-dir", default=HERE)
    ap.add_argument("--new-wallet", action="store_true")
    args = ap.parse_args()

    if args.new_wallet:
        seed = os.urandom(32)
        pk, _sk = ml_dsa.keygen(seed)
        print(json.dumps({"seed": seed.hex(), "pubkey": pk.hex(),
                          "did": did_trc.did_of(pk)}, ensure_ascii=False, indent=1))
        return

    if not args.did or not args.amount:
        raise SystemExit("用法：fund_v4.py <did> <TRC> 或 --new-wallet")
    amount = int(Decimal(args.amount) * S)
    if amount < 0:
        raise SystemExit("金额不能为负")

    seed = load_validator_seed(args.data_dir)
    pk, sk = ml_dsa.keygen(seed)
    me = did_trc.did_of(pk)

    acct = rpc(args.node, "account", {"q": me})
    if "error" in acct:
        raise SystemExit(f"读验证者账户失败：{acct['error']}")
    tx = {"version": v4.VERSION, "chain_id": v4.CHAIN_ID,
          "nonce": acct["nonce"], "from_did": me, "to_did": args.did,
          "amount": amount, "gas_limit": v4.GAS_TRANSFER,
          "gas_price": v4.COEFFICIENT, "data": ""}
    digest = v4.tx_sig_payload(tx)
    sig = ml_dsa.sign(sk, digest, CTX)
    res = rpc(args.node, "submit", {"tx": tx, "sig": sig.hex(), "from_pubkey": ""})
    if not res.get("ok"):
        raise SystemExit(f"提交失败：{res}")
    block = res.get("block") or {}
    print(f"ok  {args.did}  +{args.amount} TRC")
    print(f"    txid  {res['txid']}")
    print(f"    block {block.get('height')}  {block.get('hash')}")


if __name__ == "__main__":
    main()
