"""TRC M0 参考实现：编码 / 稀疏默克尔树 / 执行 / 出块。仅用于生成与校验测试向量。"""
import hashlib, struct

def H(*parts):
    h = hashlib.sha256()
    for p in parts: h.update(p)
    return h.digest()

ZERO32 = b"\x00" * 32
EMPTY = [ZERO32]
for _ in range(256):
    EMPTY.append(H(b"\x01", EMPTY[-1], EMPTY[-1]))
EMPTY_ROOT = EMPTY[256]

def u8(n):  return struct.pack(">B", n)
def u32(n): return struct.pack(">I", n)
def u64(n): return struct.pack(">Q", n)
def u128(n): return n.to_bytes(16, "big")   # 1 TRC = 10^18 个最小单位，余额与金额必须放得下

# ---------------- 编码 ----------------
def enc_header(version, chain_id, height, parent, tick, tx_root, state_root,
               registry_root, checkin_root, gas_used, proposer, rnd):
    return (u8(version) + u32(chain_id) + u64(height) + parent + u64(tick)
            + tx_root + state_root + registry_root + checkin_root
            + u64(gas_used) + u32(proposer) + u32(rnd))

def enc_tx(version, chain_id, nonce, frm, to, amount, gas_limit, gas_price, data=b""):
    return (u8(version) + u32(chain_id) + u64(nonce) + frm + to
            + u128(amount) + u64(gas_limit) + u64(gas_price)
            + u32(len(data)) + data)

def txid(tx_bytes): return H(tx_bytes)

def block_hash(header_bytes): return H(header_bytes)

# ---------------- 稀疏默克尔树 ----------------
def _bit(k_int, depth):
    return (k_int >> (255 - depth)) & 1

def leaf_hash(key, value):
    return H(b"\x00", key, H(value))

def _calc(items, depth):
    if not items: return EMPTY[256 - depth]
    if depth == 256: return items[0][1]
    left  = [(k, v) for k, v in items if _bit(k, depth) == 0]
    right = [(k, v) for k, v in items if _bit(k, depth) == 1]
    return H(b"\x01", _calc(left, depth + 1), _calc(right, depth + 1))

def _norm(leaves):
    """接受 bytes 或 int 键，统一成 int"""
    return sorted((int.from_bytes(k, "big") if isinstance(k, bytes) else k, v)
                  for k, v in leaves.items())

def smt_root(leaves):
    """leaves: dict[key(bytes|int), leaf_hash] -> 32B root"""
    return _calc(_norm(leaves), 0)

def smt_prove(leaves, key_int):
    """返回 256 个兄弟哈希，按 depth 0 到 255 排列。

    数字越大离根越近；smt_verify 直接以 depth 索引取用。
    """
    items = _norm(leaves)
    cur, path = items, []
    for depth in range(256):
        if not cur:
            path.append(EMPTY[256 - depth - 1])
            continue
        b = _bit(key_int, depth)
        mine   = [(k, v) for k, v in cur if _bit(k, depth) == b]
        other  = [(k, v) for k, v in cur if _bit(k, depth) != b]
        path.append(_calc(other, depth + 1))
        cur = mine
    return path

def smt_verify(key, value, path, root):
    """value=None 表示不存在（非包含证明）"""
    node = EMPTY[0] if value is None else leaf_hash(key, value)
    for depth in range(255, -1, -1):
        sib = path[depth]
        node = H(b"\x01", sib, node) if _bit(int.from_bytes(key, "big"), depth) == 1 \
               else H(b"\x01", node, sib)
    return node == root

def proof_compress(path):
    bits, sibs = bytearray(32), b""
    for depth, s in enumerate(path):
        if s != EMPTY[256 - depth - 1]:
            bits[depth // 8] |= 1 << (7 - depth % 8)
            sibs += s
    return bytes(bits) + sibs

def proof_expand(blob):
    bits, out, off = blob[:32], [], 32
    for depth in range(256):
        if (bits[depth // 8] >> (7 - depth % 8)) & 1:
            out.append(blob[off:off + 32]); off += 32
        else:
            out.append(EMPTY[256 - depth - 1])
    return out

# ---------------- 交易根 ----------------
def tx_root_of(tids):
    n = len(tids)
    if n == 0: return ZERO32
    k = 0
    while (1 << k) < n: k += 1
    lvl = [tids[i] if i < n else ZERO32 for i in range(1 << k)]
    while len(lvl) > 1:
        lvl = [H(b"\x02", lvl[i], lvl[i + 1]) for i in range(0, len(lvl), 2)]
    return lvl[0]

# ---------------- 账户与执行 ----------------
def acct_key(addr): return H(b"\x01", addr)
def enc_acct(bal, nonce, code_hash=ZERO32): return u128(bal) + u64(nonce) + code_hash

# 手续费模型（§7.9）：gas 由原语次数累加，系数全链一个
GAS_TRANSFER = 1450          # 验签 400 + 读 2 叶 512 + 写 2 叶 512 + 编码 26
GAS_BLOCK    = 30000000
COEFFICIENT = 690_000_000_000_000         # 最小单位 / gas，暂定：一次转账 ≈ 1 TRC

class State:
    def __init__(self, alloc=None):
        self.accounts = dict(alloc or {})     # addr -> (balance, nonce)
    def leaves(self):
        return {acct_key(a): leaf_hash(acct_key(a), enc_acct(b, n))
                for a, (b, n) in self.accounts.items()}
    def root(self): return smt_root(self.leaves())

def run_block(state, txs, chain_id=7001):
    """txs: list of dict(from,to,amount,fee,nonce,gas_limit,gas_price)
       返回 (new_state, gas_used, tids, executed)"""
    ordered = sorted(txs, key=lambda t: (t["src"], t["nonce"]))
    gas, tids, done = 0, [], []
    for t in ordered:
        raw = enc_tx(1, chain_id, t["nonce"], t["src"], t["dst"], t["amount"],
                     t["gas_limit"], t["gas_price"])
        tid = txid(raw)
        if gas + GAS_TRANSFER > GAS_BLOCK: break
        fee = GAS_TRANSFER * COEFFICIENT                       # 手续费只有一个来源：gas
        bal, non = state.accounts.get(t["src"], (0, 0))
        if t["nonce"] != non: continue           # nonce 不匹配：无效，不进块
        if bal < fee: continue                   # 连 gas 都付不起：不进块
        state.accounts[t["src"]] = (bal - fee, non + 1)
        gas += GAS_TRANSFER; tids.append(tid); done.append(t)   # 失败的也入块
        if bal - fee < t["amount"]: continue      # 余额不足：转账不发生，gas 不退
        bb, bn = state.accounts.get(t["dst"], (0, 0))
        state.accounts[t["dst"]] = (bb + t["amount"], bn)
    return state, gas, tids, done

# ---------------- 增量状态树 ----------------
class IncTree:
    """只重算被改动的 256 个节点。

    自底向上：从叶子沿路径走到根，每层的兄弟从 nodes 里取，取不到就是该层的空常量。
    不能自顶向下递归——那样会遍历整棵 2^256 的树。
    """
    def __init__(self):
        self.nodes = {}           # (depth, prefix) -> hash，只存非空节点

    def set(self, key, leaf_h):
        k = int.from_bytes(key, "big") if isinstance(key, bytes) else key
        self.nodes[(256, k)] = leaf_h
        for d in range(255, -1, -1):
            p = k >> (256 - d)
            e = EMPTY[255 - d]                      # 该层子树的空常量
            l = self.nodes.get((d + 1, p << 1), e)
            r = self.nodes.get((d + 1, (p << 1) | 1), e)
            self.nodes[(d, p)] = H(b"\x01", l, r)

    def root(self):
        return self.nodes.get((0, 0), EMPTY[256])

    def prove(self, key):
        k = int.from_bytes(key, "big") if isinstance(key, bytes) else key
        out = []
        for d in range(256):
            e = EMPTY[255 - d]
            out.append(self.nodes.get((d + 1, (k >> (255 - d)) ^ 1), e))
        return out

    @classmethod
    def from_leaves(cls, leaves):
        t = cls()
        for k, v in leaves.items():
            t.set(k, v)
        return t
