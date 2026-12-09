"""在运行中的 v4.4 节点上，真实部署并调用一个合约。

    python devnode/server_v4.py                     # 先起节点（8790）
    python devnode/demo_contract_v4.py              # 内置 SSTORE 合约
    python devnode/demo_contract_v4.py --artifact D:\\temp\\Counter.json
                                                    # solc 编出来的 Solidity 合约

做的事：用验证者种子签一笔部署交易（data = 初始化字节码）→ 节点里的
devnode/evm.py 真执行 EVM → 再签一笔调用交易 → 从 0x02 存储叶读出结果。
输出里的 gas、txid、storage 都是节点真实算出来的，没有预设值。
"""

import argparse
import hashlib
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "refimpl"))

import did_trc
import ml_dsa
import trc_keccak
import trc_v4 as v4

S = 10 ** 18
CTX = b"TRC-v1"

# runtime: SSTORE(0, CALLDATALOAD(0))；init 把它 RETURN 出去
TINY_INIT = "6007600c60003960076000f3" + "60003560005500"


def rpc(node: str, method: str, params: dict = None) -> dict:
    body = json.dumps({"method": method, "params": params or {}}).encode()
    req = urllib.request.Request(node.rstrip("/") + "/rpc", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser(description="v4.4 合约部署/调用演示")
    ap.add_argument("--node", default="http://127.0.0.1:8790")
    ap.add_argument("--data-dir", default=HERE)
    ap.add_argument("--artifact", default="", help="solc artifact JSON（含 bytecode/abi）")
    ap.add_argument("--value", type=int, default=42, help="写入 / set 的数值")
    args = ap.parse_args()

    key_file = os.path.join(args.data_dir, "genesis-v4-key.json")
    seed = bytes.fromhex(json.load(open(key_file, encoding="utf-8"))["seed"])
    pk, sk = ml_dsa.keygen(seed)
    did = did_trc.did_of(pk)

    if args.artifact:
        art = json.load(open(args.artifact, encoding="utf-8"))
        init = art["bytecode"].removeprefix("0x")
        names = [f.get("name") for f in art.get("abi", [])]
        if "set" in names:
            data_hex = (trc_keccak.keccak256(b"set(uint256)")[:4]
                        + args.value.to_bytes(32, "big")).hex()
            print(f"调用 set({args.value})")
        else:
            data_hex = args.value.to_bytes(32, "big").hex()
        print(f"artifact: {os.path.basename(args.artifact)}（{len(init)//2} 字节初始化代码）")
    else:
        init = TINY_INIT
        data_hex = args.value.to_bytes(32, "big").hex()
        print("内置合约：SSTORE(0, calldata[0])")

    acct = rpc(args.node, "account", {"q": did})
    if "error" in acct:
        raise SystemExit(f"读账户失败：{acct}")
    nonce = acct["nonce"]
    cid = hashlib.sha256(b"TRC:CONTRACT:" + did_trc.id32_of(pk)
                         + nonce.to_bytes(8, "big")).digest()
    cdid = did_trc.did_from_id32(cid)

    def send(tx):
        digest = v4.tx_sig_payload(tx)
        sig = ml_dsa.sign(sk, digest, CTX)
        return rpc(args.node, "submit", {"tx": tx, "sig": sig.hex(), "from_pubkey": ""})

    deploy = {"version": v4.VERSION, "chain_id": v4.CHAIN_ID, "nonce": nonce,
              "from_did": did, "to_did": cdid, "amount": 0,
              "gas_limit": 800_000, "gas_price": v4.COEFFICIENT, "data": init}
    r = send(deploy)
    if not r.get("ok"):
        raise SystemExit(f"部署失败：{r}")
    print(f"部署  txid {r['txid']}  gas {r['block']['gas_used']}  高度 {r['block']['height']}")

    acct = rpc(args.node, "account", {"q": did})
    call = {"version": v4.VERSION, "chain_id": v4.CHAIN_ID, "nonce": acct["nonce"],
            "from_did": did, "to_did": cdid, "amount": 0,
            "gas_limit": 200_000, "gas_price": v4.COEFFICIENT, "data": data_hex}
    r = send(call)
    if not r.get("ok"):
        raise SystemExit(f"调用失败：{r}")
    print(f"调用  txid {r['txid']}  gas {r['block']['gas_used']}  高度 {r['block']['height']}")

    info = rpc(args.node, "contract", {"q": cdid})
    if "error" in info:
        raise SystemExit(f"读合约失败：{info}")
    print(f"合约  {cdid}")
    print(f"      运行时代码 {info['code_size']} 字节  code_hash {info['code_hash'][:16]}…")
    for slot, val in info["storage"].items():
        print(f"      storage[{slot}] = {val}")


if __name__ == "__main__":
    main()
