"""M0.4：1000 块重放。

两件事：
1. 增量树 vs 全量树：每个检查点用两种方式各算一次根，必须相同。
2. 重放一致性：整条链从头再跑一遍，所有检查点必须相同。
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from trc_m0 import *

def rnd(seed, i, mod):
    return int.from_bytes(H(b"seed", seed, u64(i)), "big") % mod

ACCOUNTS = [H(b"acct", bytes([i]))[:20] for i in range(20)]
S = 10 ** 18
GENESIS = {a: (10_000 * S, 0) for a in ACCOUNTS}

def make_blocks(nblocks):
    """确定性生成，返回 [(txs, 期望 gas)]；不依赖任何随机库"""
    blocks, nonces = [], {a: 0 for a in ACCOUNTS}
    for b in range(nblocks):
        txs = []
        for j in range(3 + rnd(b"s", b, 5)):
            si = rnd(b"a", b * 100 + j, len(ACCOUNTS))
            di = (si + 1 + rnd(b"d", b * 100 + j, len(ACCOUNTS) - 1)) % len(ACCOUNTS)
            src, dst = ACCOUNTS[si], ACCOUNTS[di]
            amt = (1 + rnd(b"m", b * 100 + j, 500)) * S
            txs.append(dict(src=src, dst=dst, amount=amt,
                            nonce=nonces[src], gas_limit=GAS_TRANSFER, gas_price=COEFFICIENT))
            nonces[src] += 1
        blocks.append(txs)
    return blocks

def run_chain(blocks, checkpoints):
    st = State(dict(GENESIS))
    tree = IncTree.from_leaves(st.leaves())
    roots = {}
    for h, txs in enumerate(blocks, start=1):
        st, gas, tids, _ = run_block(st, txs)
        for addr, (bal, non) in st.accounts.items():
            k = acct_key(addr)
            tree.set(k, leaf_hash(k, enc_acct(bal, non)))
        if h % 100 == 0:
            inc = tree.root()
            full = smt_root(st.leaves())
            roots[h] = (inc, full)
    return roots, st

blocks = make_blocks(1000)
cp = {h for h in range(100, 1001, 100)}

print("== 第一次运行 ==")
r1, st1 = run_chain(blocks, cp)
ok = bad = 0
for h in sorted(r1):
    inc, full = r1[h]
    if inc == full: ok += 1; print(f"  块 {h:4d}  增量==全量  {inc.hex()[:16]}…")
    else: bad += 1; print(f"  块 {h:4d}  FAIL 增量!=全量")

print("== 重放 ==")
r2, st2 = run_chain(blocks, cp)
for h in sorted(r1):
    if r1[h][0] == r2[h][0]: ok += 1
    else: bad += 1; print(f"  块 {h:4d}  FAIL 重放不一致")

print(f"\n最终根 {st1.root().hex()}")
print(f"检查点 {len(r1)} 个，断言 PASS {ok} / FAIL {bad}")

json.dump({str(h): r1[h][0].hex() for h in sorted(r1)},
          open(os.path.join(HERE, "m0_replay_checkpoints.json"), "w"), indent=1)
print("检查点已写 m0_replay_checkpoints.json")
