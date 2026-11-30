"""给指定地址打一笔 TRC：走 prepare → personal_sign → submit，与钱包流程一致。"""
import importlib.util, json, os, sys, urllib.request
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location("srv", os.path.join(HERE, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)


def rpc(method, params):
    req = urllib.request.Request(
        "http://127.0.0.1:8787/rpc",
        data=json.dumps({"method": method, "params": params}).encode(),
        headers={"Content-Type": "application/json"},
    )
    return json.load(urllib.request.urlopen(req, timeout=10))


def main():
    to = sys.argv[1] if len(sys.argv) > 1 else "646dc94a8c73b9c9b93da32cfccd0e785a951148"
    trc = float(sys.argv[2]) if len(sys.argv) > 2 else 100
    amount = int(Decimal(str(trc)) * 10 ** 18)   # 1 TRC = 10^18

    key = json.load(open(ROOT + r"\devnode\genesis-key.json", encoding="utf-8"))
    priv = int(key["private_key"], 16)
    me = rpc("status", {})["address"]
    print("node  :", me, "-> ", "0x" + srv.addr_of(srv.pub_compressed(priv)).hex())

    prep = rpc("prepare", {"from": me, "to": to, "amount": amount})
    if "error" in prep:
        print("prepare failed:", prep); return 1
    digest = bytes.fromhex(prep["digest"])
    wrapped = srv.keccak256(b"\x19Ethereum Signed Message:\n32" + digest)
    sig = srv.sign(priv, wrapped).hex()

    tx = {"from": me, "to": to, "amount": amount, "nonce": prep["nonce"],
          "gas_limit": prep["gas_limit"], "gas_price": prep["gas_price"], "sig": sig}
    out = rpc("submit", {"tx": tx})
    print("submit:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
