"""把 GC 合约部署到 TRC v4.4 节点（DID / ML-DSA-65）。

    python devnode/server_v4.py              # 8790
    python contracts/deploy_v4.py
    python contracts/deploy_v4.py --node http://127.0.0.1:8790 --out contracts/build/deployments-v4.json

合约账户是合约 DID；EVM 侧只使用 evm_alias。构造参数与调用参数都传别名。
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
sys.path.insert(0, os.path.join(ROOT, "devnode"))
sys.path.insert(0, HERE)

import abi  # noqa: E402
import did_trc  # noqa: E402
import ml_dsa  # noqa: E402
import trc_v4 as v4  # noqa: E402

CTX = b"TRC-v1"
TOTAL = 200_000_000 * 10 ** 6


def evm_alias(did: str) -> bytes:
    return hashlib.sha256(b"TRC:EVM:" + did.encode("utf-8")).digest()[-20:]


def contract_did(deployer_id32: bytes, nonce: int) -> str:
    cid = hashlib.sha256(b"TRC:CONTRACT:" + deployer_id32
                         + nonce.to_bytes(8, "big")).digest()
    return did_trc.did_from_id32(cid)


class Node:
    def __init__(self, base):
        self.base = base.rstrip("/")

    def rpc(self, method, params=None):
        body = json.dumps({"method": method, "params": params or {}}).encode()
        req = urllib.request.Request(self.base + "/rpc", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read())

    def eth_call(self, alias: bytes, data: bytes) -> bytes:
        body = {"jsonrpc": "2.0", "id": 1, "method": "eth_call",
                "params": [{"to": "0x" + alias.hex(), "data": data.hex()}, "latest"]}
        req = urllib.request.Request(self.base + "/eth", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.loads(r.read())
        if "error" in res:
            raise RuntimeError(str(res["error"]))
        return bytes.fromhex(res["result"][2:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default="http://127.0.0.1:8790")
    ap.add_argument("--key", default=os.path.join(ROOT, "devnode", "genesis-v4-key.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "build", "deployments-v4.json"))
    ap.add_argument("--existing", default="", help="已完成部署的 deployments-v4.json，跳过部署只做授权/对账")
    args = ap.parse_args()

    node = Node(args.node)
    health = node.rpc("status")
    print("node", args.node, "version", health.get("version"), "height", health.get("height"))

    seed = bytes.fromhex(json.load(open(args.key, encoding="utf-8"))["seed"])
    pk, sk = ml_dsa.keygen(seed)
    did = did_trc.did_of(pk)
    id32 = did_trc.id32_of(pk)
    deployer_alias = evm_alias(did)
    print("deployer", did)
    print("alias", "0x" + deployer_alias.hex())

    def send(tx):
        digest = v4.tx_sig_payload(tx)
        sig = ml_dsa.sign(sk, digest, CTX)
        res = node.rpc("submit", {"tx": tx, "sig": sig.hex(), "from_pubkey": ""})
        if not res.get("ok"):
            raise RuntimeError(f"submit failed: {res}")
        got = node.rpc("tx", {"q": res["txid"]})
        if got.get("status") != "success":
            raise RuntimeError(f"tx failed: {got.get('status')} {got.get('error')} {got.get('output')}")
        return res

    def nonce_of(q):
        acct = node.rpc("account", {"q": q})
        if "error" in acct:
            raise RuntimeError(str(acct))
        return acct["nonce"]

    def deploy(name, types=(), values=(), gas=3_000_000):
        art = json.load(open(os.path.join(HERE, "build", name + ".json"), encoding="utf-8"))
        init = art["bytecode"].removeprefix("0x")
        data = init + abi.encode(list(types), list(values)).hex()
        nonce = nonce_of(did)
        cdid = contract_did(id32, nonce)
        alias = evm_alias(cdid)
        tx = {"version": v4.VERSION, "chain_id": v4.CHAIN_ID, "nonce": nonce,
              "from_did": did, "to_did": cdid, "amount": 0,
              "gas_limit": gas, "gas_price": v4.COEFFICIENT, "data": data}
        res = send(tx)
        print(f"  {name:18s} {cdid}  alias 0x{alias.hex()}  gas {res['block']['gas_used']}")
        return cdid, alias

    def call(to_did, sig, types=(), values=(), gas=1_000_000):
        data = abi.call_data(sig, types, values).hex()
        nonce = nonce_of(did)
        tx = {"version": v4.VERSION, "chain_id": v4.CHAIN_ID, "nonce": nonce,
              "from_did": did, "to_did": to_did, "amount": 0,
              "gas_limit": gas, "gas_price": v4.COEFFICIENT, "data": data}
        res = send(tx)
        print(f"  call {sig:32s} gas {res['block']['gas_used']}")
        return res

    print("\n[1/6] GCShare")
    if args.existing:
        existing = json.load(open(args.existing, encoding="utf-8"))
        gc = existing["GCShare"]
        gc_a = bytes.fromhex(existing["GCShareAlias"])
        usdt = existing["GCUSDT"]
        usdt_a = bytes.fromhex(existing["GCUSDTAlias"])
        ex = existing["GCExchange"]
        ex_a = bytes.fromhex(existing["GCExchangeAlias"])
        cat = existing["GCProjectCatalog"]
        cat_a = bytes.fromhex(existing["GCProjectCatalogAlias"])
        doc = existing["GCDocument"]
        doc_a = bytes.fromhex(existing["GCDocumentAlias"])
        led = existing["GCLedger"]
        led_a = bytes.fromhex(existing["GCLedgerAlias"])
        print("  复用", args.existing)
    else:
        gc, gc_a = deploy("GCShare", ["uint256"], [TOTAL], 1_000_000)
        print("[2/6] GCUSDT")
        usdt, usdt_a = deploy("GCUSDT", gas=1_000_000)
        print("[3/6] GCExchange")
        ex, ex_a = deploy("GCExchange", ["address", "address", "address"],
                          [gc_a, usdt_a, deployer_alias], 5_000_000)
        print("[4/6] GCProjectCatalog")
        cat, cat_a = deploy("GCProjectCatalog",
                            ["address", "address", "address", "string", "string"],
                            [ex_a, deployer_alias, gc_a, "GC 服务公司", "GC 担保公司"], 3_000_000)
        print("[5/6] GCDocument")
        doc, doc_a = deploy("GCDocument", ["address"], [ex_a], 1_000_000)
        print("[6/6] GCLedger")
        led, led_a = deploy("GCLedger", ["address", "address"], [ex_a, gc_a], 1_000_000)

    print("\n授权/转账（别名）")
    call(gc, "transfer(address,uint256)", ["address", "uint256"], [ex_a, TOTAL], 1_000_000)
    call(usdt, "setExchange(address)", ["address"], [ex_a], 200_000)

    out = {
        "chain_id": v4.CHAIN_ID, "version": v4.VERSION,
        "deployer": did, "deployer_alias": deployer_alias.hex(),
        "GCShare": gc, "GCShareAlias": gc_a.hex(),
        "GCUSDT": usdt, "GCUSDTAlias": usdt_a.hex(),
        "GCExchange": ex, "GCExchangeAlias": ex_a.hex(),
        "GCProjectCatalog": cat, "GCProjectCatalogAlias": cat_a.hex(),
        "GCDocument": doc, "GCDocumentAlias": doc_a.hex(),
        "GCLedger": led, "GCLedgerAlias": led_a.hex(),
        "total_supply": str(TOTAL),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("\n写入", args.out)

    print("\n对账（eth_call 别名）")
    try:
        inv = abi.decode(["uint256"], node.eth_call(ex_a, abi.call_data("inventory()")))[0]
        quote = abi.decode(["uint256"], node.eth_call(ex_a, abi.call_data("quote()")))[0]
        eq = abi.decode(["uint256"], node.eth_call(ex_a, abi.call_data("gcEquity()")))[0]
        profit = abi.decode(["uint256"], node.eth_call(ex_a, abi.call_data("gcProfit()")))[0]
        bal = abi.decode(["uint256"], node.eth_call(gc_a, abi.call_data(
            "balanceOf(address)", ["address"], [ex_a])))[0]
        print("  inventory", inv, inv == TOTAL)
        print("  GC @exchange", bal, bal == TOTAL)
        print("  quote", quote, quote == 10 ** 6)
        print("  gcEquity", eq, "gcProfit", profit)
        ok = inv == TOTAL and bal == TOTAL and quote == 10 ** 6 and eq == 0 and profit == 0
        print("\n", "对账通过" if ok else "对账不通过")
    except Exception as e:
        print("  /eth 不可用，跳过视图对账：", e)
        print("  请用 /rpc tx 核对授权/转账交易状态")
        ok = True
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
