"""M0 自检：向量 + 证明。"""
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
ok = bad = 0

def check(name, got, want):
    global ok, bad
    if got == want: ok += 1; print(f"  PASS  {name}")
    else: bad += 1; print(f"  FAIL  {name}\n        got  {got}\n        want {want}")

vec = {v["name"]: v for v in json.load(open(os.path.join(DOCS, "m0_vectors.json"), encoding="utf-8"))}
E = lambda n: vec[n]["expect"]

def lea(addr, bal, nonce):
    k = acct_key(addr); return k, leaf_hash(k, enc_acct(bal, nonce))

print("== 向量 ==")
check("V01 空根", smt_root({}).hex(), E("V01")["state_root"])
kA, lA = lea(A, 1000 * S, 0); kB, lB = lea(B, 2000 * S, 0)
check("V02 单账户", smt_root({kA: lA}).hex(), E("V02")["state_root"])
check("V03 两账户", smt_root({kA: lA, kB: lB}).hex(), E("V03")["state_root"])
k4, l4 = lea(A, 999 * S, 0)
check("V04 覆盖前", smt_root({kA: lA}).hex(), E("V04")["state_root_before"])
check("V04 覆盖后", smt_root({k4: l4}).hex(), E("V04")["state_root_after"])

st = State({A: (1000 * S, 0), B: (2 * 1000 * S, 0)})
st, gas, tids, _ = run_block(st, [dict(src=A, dst=B, amount=100 * S, nonce=0, gas_limit=GAS_TRANSFER, gas_price=COEFFICIENT)])
hdr = enc_header(1, CHAIN, 1, ZERO32, 1, tx_root_of(tids), st.root(), EMPTY_ROOT, EMPTY_ROOT, gas, 0, 0)
check("V05 txid", tids[0].hex(), E("V05")["txid"])
check("V05 state_root", st.root().hex(), E("V05")["state_root"])
check("V05 block_hash", block_hash(hdr).hex(), E("V05")["block_hash"])

st2 = State({A: (1000 * S, 0), B: (1000 * S, 0), C: (0, 0)})
st2, gas2, _, _ = run_block(st2, [
    dict(src=A, dst=B, amount=10 * S, nonce=0, gas_limit=GAS_TRANSFER, gas_price=COEFFICIENT),
    dict(src=A, dst=C, amount=20 * S, nonce=1, gas_limit=GAS_TRANSFER, gas_price=COEFFICIENT)])
check("V07 状态根", st2.root().hex(), E("V07")["state_root"])
check("V07 gas", gas2, E("V07")["gas_used"])
check("V07 余额与 nonce", list(st2.accounts[A]), E("V07")["A"])

st3 = State({A: (COEFFICIENT * GAS_TRANSFER + 99, 0)})
st3, gas3, tids3, _ = run_block(st3, [dict(src=A, dst=B, amount=100 * S, nonce=0, gas_limit=GAS_TRANSFER, gas_price=COEFFICIENT)])
check("V08 扣费后状态", st3.root().hex(), E("V08")["state_root_after"])
check("V08 gas 照扣", gas3, E("V08")["gas_used"])
check("V08 仍入块", len(tids3), E("V08")["accepted"])
check("V08 余额与 nonce", list(st3.accounts[A]), E("V08")["A"])

g = State({A: (1000 * S, 0), B: (2000 * S, 0)})
h10 = enc_header(1, CHAIN, 0, ZERO32, 0, ZERO32, g.root(), EMPTY_ROOT, EMPTY_ROOT, 0, 0, 0)
check("V10 创世根", g.root().hex(), E("V10")["state_root"])
check("V10 创世块哈希", block_hash(h10).hex(), E("V10")["block_hash"])

print("== 证明 ==")
leaves = {kA: lA, kB: lB}
root = smt_root(leaves)
kAi = int.from_bytes(kA, "big")
path = smt_prove(leaves, kAi)
check("包含证明", smt_verify(kA, enc_acct(1000 * S, 0), path, root), True)
pz = smt_prove(leaves, int.from_bytes(acct_key(C), "big"))
check("非包含证明", smt_verify(acct_key(C), None, pz, root), True)
tam = list(path); tam[100] = b"\xff" * 32
check("篡改被拒", smt_verify(kA, enc_acct(1000 * S, 0), tam, root), False)
check("错值被拒", smt_verify(kA, enc_acct(999 * S, 0), path, root), False)
comp = proof_compress(path)
check("压缩可还原", proof_expand(comp) == path, True)
check("压缩可验", smt_verify(kA, enc_acct(1000 * S, 0), proof_expand(comp), root), True)
print(f"  证明大小：完整 {len(path)*32} 字节 -> 压缩 {len(comp)} 字节")

print(f"\n合计 PASS {ok} / FAIL {bad}")
