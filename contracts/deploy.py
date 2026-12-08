"""把 GC 合约部署到 TRC devnode，并做上线前对账。

用法（节点已在 http://127.0.0.1:8787 运行）：
    python contracts/deploy.py
    python contracts/deploy.py --node http://127.0.0.1:8787 --key ../devnode/genesis-key.json
    python contracts/deploy.py --out build/deployments.json

部署顺序：GC份额 → 结算币 → 兑换 → 目录 → 投票文档 → 积分 → 授权/转账。
"""
import argparse
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "devnode"))
sys.path.insert(0, HERE)

import abi  # noqa: E402
from trc_sig import eip55, personal_sign  # noqa: E402

ZERO = "0" * 40


def norm(a):
    """地址比较统一成小写去前缀。"""
    return str(a).lower().replace("0x", "")


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")

    def _post(self, path, body):
        req = urllib.request.Request(
            self.base + path, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode())

    def rpc(self, method, params=None):
        return self._post("/rpc", {"method": method, "params": params or {}})

    def health(self):
        try:
            with urllib.request.urlopen(self.base + "/health", timeout=3) as r:
                return json.loads(r.read().decode())
        except Exception:
            return None


class Deployer:
    def __init__(self, client, priv):
        self.c = client
        self.priv = priv
        from trc_sig import addr_of, pub_compressed

        self.addr = addr_of(pub_compressed(int.from_bytes(priv, "big"))).hex()

    def acct(self):
        return self.c.rpc("account", {"q": self.addr})

    def send(self, data_hex, to=""):
        nonce = int(self.acct()["nonce"])
        prep = self.c.rpc("prepare", {"from": self.addr, "to": to,
                                      "amount": 0, "data": data_hex})
        if "error" in prep:
            raise RuntimeError("prepare: " + prep["error"])
        digest = bytes.fromhex(prep["digest"])
        sig = personal_sign(self.priv, digest)
        tx = {"from": self.addr, "to": prep["to"], "amount": 0,
              "nonce": prep["nonce"], "gas_limit": prep["gas_limit"],
              "gas_price": prep["gas_price"], "data": prep["data"],
              "sig": sig.hex(), "scheme": "personal"}
        out = self.c.rpc("submit", {"tx": tx})
        if "error" in out:
            raise RuntimeError("submit: " + out["error"])
        return self.wait(out["txid"])

    def wait(self, txid, timeout=180):
        t0 = time.time()
        while time.time() - t0 < timeout:
            got = self.c.rpc("tx", {"q": txid})
            if "tx" in got and got.get("block") is not None:
                t = got["tx"]
                if t["status"] != "success":
                    raise RuntimeError("tx failed: %s %s" % (txid, t.get("error", "")))
                return t
            time.sleep(1.0)
        raise RuntimeError("tx timeout: " + txid)

    def transfer(self, to, amount):
        """原生 TRC 转账（给测试用户发手续费）。"""
        prep = self.c.rpc("prepare", {"from": self.addr, "to": to, "amount": amount})
        if "error" in prep:
            raise RuntimeError("prepare: " + prep["error"])
        digest = bytes.fromhex(prep["digest"])
        sig = personal_sign(self.priv, digest)
        out = self.c.rpc("submit", {"tx": {
            "from": self.addr, "to": to, "amount": amount, "nonce": prep["nonce"],
            "gas_limit": prep["gas_limit"], "gas_price": prep["gas_price"],
            "data": "", "sig": sig.hex(), "scheme": "personal"}})
        if "error" in out:
            raise RuntimeError("submit: " + out["error"])
        return self.wait(out["txid"])

    def call(self, to, sig, types=(), values=()):
        data = abi.call_data(sig, types, values).hex()
        prep = self.c.rpc("prepare", {"from": self.addr, "to": to, "amount": 0, "data": data})
        if "error" in prep:
            raise RuntimeError("prepare: " + prep["error"])
        digest = bytes.fromhex(prep["digest"])
        sig65 = personal_sign(self.priv, digest)
        tx = {"from": self.addr, "to": prep["to"], "amount": 0,
              "nonce": prep["nonce"], "gas_limit": prep["gas_limit"],
              "gas_price": prep["gas_price"], "data": prep["data"],
              "sig": sig65.hex(), "scheme": "personal"}
        out = self.c.rpc("submit", {"tx": tx})
        if "error" in out:
            raise RuntimeError("submit: " + out["error"])
        return self.wait(out["txid"])

    def deploy(self, name, types=(), values=()):
        art = json.load(open(os.path.join(HERE, "build", name + ".json"), encoding="utf-8"))
        data = art["bytecode"][2:] + abi.encode(list(types), list(values)).hex()
        t = self.send(data)
        return t["to"]

    def read(self, to, sig, types=(), values=(), out=("uint256",)):
        body = {"jsonrpc": "2.0", "id": 1, "method": "eth_call",
                "params": [{"to": to, "data": abi.call_data(sig, types, values).hex()}, "latest"]}
        res = self.c._post("/eth", body)["result"]
        raw = bytes.fromhex(res[2:])
        return abi.decode(list(out), raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default=os.environ.get("TRC_NODE", "http://127.0.0.1:8787"))
    ap.add_argument("--key", default=os.path.join(ROOT, "devnode", "genesis-key.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "build", "deployments.json"))
    args = ap.parse_args()

    c = Client(args.node)
    h = c.health()
    if not h:
        sys.exit("节点不可达：%s\n先在另一个窗口运行 python devnode/server.py" % args.node)
    print("node", args.node, "height", h["height"])

    key = json.load(open(args.key, encoding="utf-8"))
    priv = bytes.fromhex(key["private_key"])
    d = Deployer(c, priv)
    print("deployer", eip55(bytes.fromhex(d.addr)))

    total = 200_000_000 * 10 ** 6
    print("\n[1/6] GCShare(GC份额)")
    gc = d.deploy("GCShare", ["uint256"], [total])
    print("  ", gc)
    print("[2/6] GCUSDT")
    usdt = d.deploy("GCUSDT")
    print("  ", usdt)
    print("[3/6] GCExchange")
    ex = d.deploy("GCExchange", ["address", "address", "address"], [gc, usdt, d.addr])
    print("  ", ex)
    print("[4/6] GCProjectCatalog")
    cat = d.deploy("GCProjectCatalog",
                   ["address", "address", "address", "string", "string"],
                   [ex, d.addr, gc, "GC 服务公司", "GC 担保公司"])
    print("  ", cat)
    print("[5/6] GCDocument")
    doc = d.deploy("GCDocument", ["address"], [ex])
    print("  ", doc)
    print("[6/6] GCLedger")
    led = d.deploy("GCLedger", ["address", "address"], [ex, gc])
    print("  ", led)

    print("\n授权与转账")
    d.call(gc, "transfer(address,uint256)", ["address", "uint256"], [ex, total])
    print("  GC份额全额转入兑换合约")
    d.call(usdt, "setExchange(address)", ["address"], [ex])
    print("  结算币绑定兑换合约")

    out = {"chain_id": h["chain_id"], "height": h["height"], "deployer": d.addr,
           "GCShare": gc, "GCUSDT": usdt, "GCExchange": ex,
           "GCProjectCatalog": cat, "GCDocument": doc, "GCLedger": led,
           "total_supply": str(total)}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("\n地址写入", args.out)

    # 上线对账
    inv = d.read(ex, "inventory()")[0]
    quote = d.read(ex, "quote()")[0]
    equity = d.read(ex, "gcEquity()")[0]
    profit = d.read(ex, "gcProfit()")[0]
    bal_ex = d.read(gc, "balanceOf(address)", ["address"], [ex])[0]
    usdt_ex = d.read(usdt, "exchange()", out=("address",))[0]
    proxy = d.read(ex, "proxy()", out=("address",))[0]
    print("\n对账")
    print("  inventory      ", inv, "==", total, inv == total)
    print("  GC份额 @兑换    ", bal_ex, "==", total, bal_ex == total)
    print("  quote          ", quote, "== 1e6", quote == 10 ** 6)
    print("  gcEquity       ", equity)
    print("  gcProfit       ", profit)
    print("  结算币 exchange ", usdt_ex, "==", ex, norm(usdt_ex) == norm(ex))
    print("  proxy(服务公司) ", proxy, "==", d.addr, norm(proxy) == norm(d.addr))
    ok = (inv == total and bal_ex == total and quote == 10 ** 6
          and norm(usdt_ex) == norm(ex) and norm(proxy) == norm(d.addr)
          and equity == 0 and profit == 0)
    print("\n", "对账通过" if ok else "对账不通过")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
