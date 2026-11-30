"""用参考实现生成十个向量（唯一真相源）。"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)          # TRC 工程根
DOCS = os.path.join(ROOT, "docs")     # 生产档目录
sys.path.insert(0, HERE)
from trc_m0 import *

S = 10 ** 18   # 1 TRC

A = bytes.fromhex("00000000000000000000000000000000000000a1")
B = bytes.fromhex("00000000000000000000000000000000000000b2")
C = bytes.fromhex("00000000000000000000000000000000000000c3")
CHAIN = 7001
out = []

def leaf(addr, bal, nonce):
    k = acct_key(addr); return k, leaf_hash(k, enc_acct(bal, nonce))

out.append({"name": "V01", "desc": "空状态树根",
            "expect": {"state_root": smt_root({}).hex()}})

k, l = leaf(A, 1000 * S, 0)
out.append({"name": "V02", "desc": "单账户 A balance=1000 nonce=0",
            "expect": {"state_root": smt_root({k: l}).hex()}})

kA, lA = leaf(A, 1000 * S, 0); kB, lB = leaf(B, 2000 * S, 0)
r3 = smt_root({kA: lA, kB: lB})
out.append({"name": "V03", "desc": "A 1000 + B 2000",
            "expect": {"state_root": r3.hex()}})

k4, l4 = leaf(A, 999 * S, 0)
out.append({"name": "V04", "desc": "同键覆盖 1000 -> 999",
            "expect": {"state_root_before": smt_root({kA: lA}).hex(),
                       "state_root_after": smt_root({k4: l4}).hex()}})

st = State({A: (1000 * S, 0), B: (2 * 1000 * S, 0)})
st, gas, tids, _ = run_block(st, [dict(src=A, dst=B, amount=100 * S, nonce=0,
                                       gas_limit=GAS_TRANSFER, gas_price=COEFFICIENT)])
hdr = enc_header(1, CHAIN, 1, ZERO32, 1, tx_root_of(tids), st.root(), EMPTY_ROOT, EMPTY_ROOT, gas, 0, 0)
out.append({"name": "V05", "desc": "A->B 100，手续费 84000",
            "expect": {"txid": tids[0].hex(), "tx_root": tx_root_of(tids).hex(),
                       "state_root": st.root().hex(), "block_hash": block_hash(hdr).hex(),
                       "gas_used": gas}})

t0 = enc_tx(1, CHAIN, 0, A, B, 10, GAS_TRANSFER, 4)
t1 = enc_tx(1, CHAIN, 1, A, C, 20, GAS_TRANSFER, 4)
out.append({"name": "V06", "desc": "同账户 nonce 0 / 1 的 txid",
            "expect": {"txid_nonce0": txid(t0).hex(), "txid_nonce1": txid(t1).hex()}})

st2 = State({A: (1000 * S, 0), B: (1000 * S, 0), C: (0, 0)})
st2, gas2, _, _ = run_block(st2, [
    dict(src=A, dst=B, amount=10 * S, nonce=0, gas_limit=GAS_TRANSFER, gas_price=COEFFICIENT),
    dict(src=A, dst=C, amount=20 * S, nonce=1, gas_limit=GAS_TRANSFER, gas_price=COEFFICIENT)])
out.append({"name": "V07", "desc": "两笔执行后",
            "expect": {"state_root": st2.root().hex(), "gas_used": gas2,
                       "A": list(st2.accounts[A])}})

st3 = State({A: (COEFFICIENT * GAS_TRANSFER + 99, 0)})
before = st3.root()
st3, gas3, tids3, _ = run_block(st3, [dict(src=A, dst=B, amount=100 * S, nonce=0,
                                          gas_limit=GAS_TRANSFER, gas_price=COEFFICIENT)])
out.append({"name": "V08", "desc": "余额差 1 个单位：扣 gas、转账失败、交易仍入块",
            "expect": {"state_root": before.hex(), "state_root_after": st3.root().hex(),
                       "gas_used": gas3, "accepted": len(tids3),
                       "A": list(st3.accounts[A])}})

out.append({"name": "V09", "desc": "满块截断",
            "expect": {"max_tx": GAS_BLOCK // GAS_TRANSFER,
                       "gas_used": (GAS_BLOCK // GAS_TRANSFER) * GAS_TRANSFER,
                       "leftover": GAS_BLOCK - (GAS_BLOCK // GAS_TRANSFER) * GAS_TRANSFER}})

g = State({A: (1000 * S, 0), B: (2000 * S, 0)})
h10 = enc_header(1, CHAIN, 0, ZERO32, 0, ZERO32, g.root(), EMPTY_ROOT, EMPTY_ROOT, 0, 0, 0)
out.append({"name": "V10", "desc": "创世 chain_id=7001",
            "expect": {"state_root": g.root().hex(), "block_hash": block_hash(h10).hex(),
                       "empty_root": EMPTY_ROOT.hex()}})

json.dump(out, open(os.path.join(DOCS, "m0_vectors.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("generated", len(out), "vectors")
