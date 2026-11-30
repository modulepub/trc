"""TRC 单节点（参考实现，用于本地部署与演示）。

复用 refimpl/trc_m0.py 的编码与状态树，保证与十个测试向量同一套字节规则。
合约层未实现；名称索引（0x08）按白皮书预留。
"""
import hashlib, hmac, json, os, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "refimpl"))
from evm import EVM
from trc_m0 import (H, EMPTY, EMPTY_ROOT, GAS_TRANSFER, COEFFICIENT, GAS_BLOCK,
                    acct_key, enc_acct, enc_header, enc_tx, leaf_hash, smt_root,
                    txid, tx_root_of, ZERO32, u32, u64, u128)

CHAIN_ID = 7001
TOTAL_SUPPLY = 10 ** 27          # 10 亿 TRC，1 TRC = 10^18
GENESIS_BALANCE = 5 * 10 ** 26   # 创世半量
GENESIS_STAKE = 10 ** 22         # 10,000 TRC
TOLERANCE_MS = 120_000        # 顺位监督的忍耐值：现实时间 2 分钟（实现锚定，不进共识）
MIN_STAKE = 10 ** 21          # 最低质押：1,000 笔转账的手续费（≈1,000 TRC）
ADMIT_TTL = 100               # 受理指令的有效高度窗口
CONTRACT_GAS = 200_000        # 合约部署/调用的 gas_limit（预付上限，按实际执行扣费）
DEPLOY_BASE = 64_000          # 部署基础 gas（§7.9.3：1 KB 代码约 64,000）
CALL_BASE = 21_000            # 调用基础 gas
LOCK = threading.Lock()
DATA_DIR = os.environ.get("TRC_DATA_DIR", HERE)
os.makedirs(DATA_DIR, exist_ok=True)
KEY_FILE = os.path.join(DATA_DIR, "genesis-key.json")
CHAIN_FILE = os.path.join(DATA_DIR, "chain.json")

# ---------------- secp256k1（纯 Python，够本地用） ----------------
P = 2 ** 256 - 2 ** 32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8


def _add(p, q):
    if p is None: return q
    if q is None: return p
    if p[0] == q[0] and (p[1] + q[1]) % P == 0: return None
    if p == q:
        l = 3 * p[0] * p[0] * pow(2 * p[1], P - 2, P) % P
    else:
        l = (q[1] - p[1]) * pow(q[0] - p[0], P - 2, P) % P
    x = (l * l - p[0] - q[0]) % P
    return (x, (l * (p[0] - x) - p[1]) % P)


def _mul(k, p):
    r = None
    while k:
        if k & 1: r = _add(r, p)
        p = _add(p, p)
        k >>= 1
    return r


def pub_compressed(priv):
    x, y = _mul(priv, (GX, GY))
    return bytes([2 + (y & 1)]) + x.to_bytes(32, "big")


def sign(priv, digest: bytes):
    z = int.from_bytes(digest, "big") % N
    while True:
        k = int.from_bytes(os.urandom(32), "big") % N
        if k == 0: continue
        R = _mul(k, (GX, GY))
        r = R[0] % N
        if r == 0: continue
        s = (pow(k, N - 2, N) * (z + r * priv)) % N
        if s == 0: continue
        recid = (R[1] & 1) | (2 if R[0] >= N else 0)
        if s > N // 2:
            s = N - s
            recid ^= 1
        return r.to_bytes(32, "big") + s.to_bytes(32, "big") + bytes([recid])


def recover(digest: bytes, sig65: bytes):
    r = int.from_bytes(sig65[:32], "big")
    s = int.from_bytes(sig65[32:64], "big")
    recid = sig65[64]
    x = r + (N if recid & 2 else 0)
    if x >= P: return None
    y2 = (pow(x, 3, P) + 7) % P
    y = pow(y2, (P + 1) // 4, P)
    if (y * y) % P != y2: return None
    if (y & 1) != (recid & 1): y = P - y
    R = (x, y)
    z = int.from_bytes(digest, "big") % N
    rinv = pow(r, N - 2, N)
    q = _add(_mul(s * rinv % N, R), _mul((-z * rinv) % N, (GX, GY)))
    return bytes([2 + (q[1] & 1)]) + q[0].to_bytes(32, "big")


# ---------------- keccak256（EVM 地址与 EIP-191 验签） ----------------
_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
       0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
       0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
       0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
       0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
       0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_ROT = [0, 1, 62, 28, 27, 36, 44, 6, 55, 20, 3, 10, 43, 25, 39,
        41, 45, 15, 21, 8, 18, 2, 61, 56, 14]
_MASK = (1 << 64) - 1


def _rol(x, n):
    return ((x << n) | (x >> (64 - n))) & _MASK if n else x


def _keccak_f(A):
    for rc in _RC:
        C = [A[x] ^ A[x + 5] ^ A[x + 10] ^ A[x + 15] ^ A[x + 20] for x in range(5)]
        D = [C[(x - 1) % 5] ^ _rol(C[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                A[x + 5 * y] ^= D[x]
        B = [0] * 25
        for x in range(5):
            for y in range(5):
                B[y + 5 * ((2 * x + 3 * y) % 5)] = _rol(A[x + 5 * y], _ROT[x + 5 * y])
        for x in range(5):
            for y in range(5):
                A[x + 5 * y] = (B[x + 5 * y] ^ ((~B[(x + 1) % 5 + 5 * y]) & B[(x + 2) % 5 + 5 * y])) & _MASK
        A[0] ^= rc


def keccak256(data: bytes) -> bytes:
    rate, p = 136, bytearray(data)
    p.append(0x01)
    while len(p) % rate != rate - 1:
        p.append(0)
    p.append(0x80)
    A = [0] * 25
    for off in range(0, len(p), rate):
        blk = p[off:off + rate]
        for i in range(17):
            A[i] ^= int.from_bytes(blk[i * 8:i * 8 + 8], "little")
        _keccak_f(A)
    return b"".join(A[i].to_bytes(8, "little") for i in range(4))


def uncompress(pub33: bytes) -> bytes:
    x = int.from_bytes(pub33[1:], "big")
    y = pow((x * x * x + 7) % P, (P + 1) // 4, P)
    if (y & 1) != (pub33[0] & 1):
        y = P - y
    return x.to_bytes(32, "big") + y.to_bytes(32, "big")


def eip55(addr20: bytes) -> str:
    h = keccak256(addr20.hex().encode()).hex()
    return "0x" + "".join(c.upper() if int(h[i], 16) >= 8 else c
                          for i, c in enumerate(addr20.hex()))


def recover_sig(digest: bytes, sig65: bytes):
    """接受 v=27/28 或 0/1；钱包给出的是前者。"""
    if len(sig65) != 65:
        return None
    v = sig65[64]
    recid = v - 27 if v >= 27 else v
    if recid not in (0, 1, 2, 3):
        return None
    return recover(digest, sig65[:64] + bytes([recid]))


def addr_of(pub33: bytes) -> bytes:
    """与 EVM 同一派生：keccak256(未压缩公钥)[-20:]，钱包地址即链上地址。"""
    return keccak256(uncompress(pub33))[12:]


def verify_wallet(digest32: bytes, sig65: bytes):
    """钱包的 personal_sign：签的是 keccak('\x19Ethereum Signed Message:\n32' ‖ digest)。"""
    wrapped = keccak256(b"\x19Ethereum Signed Message:\n32" + digest32)
    return recover_sig(wrapped, sig65)


EIP712_DOMAIN_TYPE = b"EIP712Domain(string name,string version,uint256 chainId)"
EIP712_TRANSFER_TYPE = (b"Transfer(address from,address to,uint256 amount,uint64 nonce,"
                        b"uint64 gasLimit,uint64 gasPrice,bytes32 digest,string displayAmount)")
UNIT = 10 ** 18


def fmt_trc(units: int) -> str:
    """22000000000000000000 -> '22 TRC'，最多 8 位小数。"""
    whole, frac = divmod(int(units), UNIT)
    if frac == 0:
        return "%d TRC" % whole
    return ("%d.%s TRC" % (whole, ("%018d" % frac).rstrip("0"))[: 18])


def eip712_domain_hash() -> bytes:
    return keccak256(keccak256(EIP712_DOMAIN_TYPE) + keccak256(b"TRC")
                     + keccak256(b"1") + CHAIN_ID.to_bytes(32, "big"))


EIP712_TRANSFER_TYPE_LEGACY = (b"Transfer(address from,address to,uint256 amount,uint64 nonce,"
                               b"uint64 gasLimit,uint64 gasPrice,bytes32 digest)")


def eip712_transfer_hash_legacy(frm_b, to_b, amount, nonce, gl, gp, digest) -> bytes:
    enc = (keccak256(EIP712_TRANSFER_TYPE_LEGACY)
           + frm_b.rjust(32, b"\0") + to_b.rjust(32, b"\0")
           + amount.to_bytes(32, "big") + nonce.to_bytes(32, "big")
           + gl.to_bytes(32, "big") + gp.to_bytes(32, "big") + digest)
    return keccak256(b"\x19\x01" + eip712_domain_hash() + keccak256(enc))


def eip712_transfer_hash(frm_b, to_b, amount, nonce, gl, gp, digest, display="") -> bytes:
    enc = (keccak256(EIP712_TRANSFER_TYPE)
           + frm_b.rjust(32, b"\0") + to_b.rjust(32, b"\0")
           + amount.to_bytes(32, "big") + nonce.to_bytes(32, "big")
           + gl.to_bytes(32, "big") + gp.to_bytes(32, "big") + digest
           + keccak256(display.encode()))
    return keccak256(b"\x19\x01" + eip712_domain_hash() + keccak256(enc))


# ---------------- RLP 与 EVM 原始交易 ----------------
EVM_GAS = 21000
EVM_GAS_PRICE = 47642857142857             # 21000 × 此值 ≈ 1.0005×10^18 = 1.0005 TRC


def rlp_len(n, offset):
    if n <= 55:
        return bytes([offset + n])
    ln = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([offset + 55 + len(ln)]) + ln


def rlp_encode(x):
    if isinstance(x, int):
        x = x.to_bytes((x.bit_length() + 7) // 8, "big") if x else b""
    if isinstance(x, bytes):
        if len(x) == 1 and x[0] < 0x80:
            return x
        return rlp_len(len(x), 0x80) + x
    payload = b"".join(rlp_encode(i) for i in x)
    return rlp_len(len(payload), 0xc0) + payload


def rlp_decode(b, pos=0):
    """返回 (item, 新位置)；item 为 bytes 或 list。"""
    first = b[pos]
    if first < 0x80:
        return b[pos:pos + 1], pos + 1
    if first <= 0xb7:
        n = first - 0x80
        return b[pos + 1:pos + 1 + n], pos + 1 + n
    if first <= 0xbf:
        ln = first - 0xb7
        n = int.from_bytes(b[pos + 1:pos + 1 + ln], "big")
        st = pos + 1 + ln
        return b[st:st + n], st + n
    if first <= 0xf7:
        n = first - 0xc0
        st = pos + 1
        out, end = [], st + n
        while st < end:
            item, st = rlp_decode(b, st)
            out.append(item)
        return out, end
    ln = first - 0xf7
    n = int.from_bytes(b[pos + 1:pos + 1 + ln], "big")
    st = pos + 1 + ln
    end = st + n
    out = []
    while st < end:
        item, st = rlp_decode(b, st)
        out.append(item)
    return out, end


def _int(x):
    return int.from_bytes(x, "big") if isinstance(x, (bytes, bytearray)) and x else (0 if isinstance(x, (bytes, bytearray)) else int(x))


def evm_decode(raw: bytes):
    """解出 (from_bytes, to_bytes, value, nonce, eth_hash)；失败抛异常。"""
    if not raw:
        raise ValueError("empty tx")
    if raw[0] == 0x02:                     # EIP-1559
        items, _ = rlp_decode(raw, 1)
        chain_id, nonce, max_prio, max_fee, gas, to, value, data, access, yparity, r, s = items
        payload = b"\x02" + rlp_encode([chain_id, nonce, max_prio, max_fee, gas, to, value, data, access])
        h = keccak256(payload)
        sig = _int(r).to_bytes(32, "big") + _int(s).to_bytes(32, "big") + bytes([_int(yparity) & 1])
    else:                                   # legacy（含 EIP-155）
        items, _ = rlp_decode(raw, 0)
        nonce, gas_price, gas, to, value, data, v, r, s = items
        v = _int(v)
        if v >= 35:
            chain_id = (v - 35) // 2
            parity = (v - 35) % 2
            payload = rlp_encode([nonce, gas_price, gas, to, value, data, chain_id, 0, 0])
        else:
            parity = v - 27
            payload = rlp_encode([nonce, gas_price, gas, to, value, data])
        h = keccak256(payload)
        sig = _int(r).to_bytes(32, "big") + _int(s).to_bytes(32, "big") + bytes([parity & 1])
    pub = recover_sig(h, sig)
    if pub is None:
        raise ValueError("bad signature")
    return addr_of(pub), (to if isinstance(to, bytes) else b""), _int(value), _int(nonce), keccak256(raw).hex()


def strip_addr(a: str) -> str:
    """接受 0x 前缀、t 前缀或裸十六进制，链上编码永远是 20 字节。"""
    a = (a or "").strip()
    if a[:2].lower() == "0x":
        a = a[2:]
    elif a[:1] in ("t", "T"):
        a = a[1:]
    return a.lower()


def unhex(s) -> bytes:
    s = str(s).strip()
    if s[:2].lower() == "0x":
        s = s[2:]
    return bytes.fromhex(s)


def admit_digest(inst) -> bytes:
    return H(b"TRC:ADMIT:", bytes.fromhex(inst["pub"]), u32(int(inst["slot"])),
             u64(int(inst["stake"])), str(inst.get("endpoint", "")).encode(),
             u64(int(inst["expire"])))


def probe_health(endpoint):
    """受理节点先核验申请节点的服务网络：/health 可达、chain_id 一致、2 秒内响应。"""
    if not endpoint:
        return False, "未提供服务地址"
    url = endpoint.rstrip("/") + "/health"
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            if r.status != 200:
                return False, "健康检查返回 %d" % r.status
            d = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return False, "服务不可达：%s" % e
    if int(d.get("chain_id", 0)) != CHAIN_ID:
        return False, "chain_id 不符：%r" % d.get("chain_id")
    return True, ""


# ---------------- 链 ----------------
def load_or_create_key():
    if os.path.exists(KEY_FILE):
        d = json.load(open(KEY_FILE, encoding="utf-8"))
        return bytes.fromhex(d["private_key"])
    priv = int.from_bytes(os.urandom(32), "big") % N
    if priv == 0: priv = 1
    pub = pub_compressed(priv)
    d = {"private_key": priv.to_bytes(32, "big").hex(),
         "public_key_compressed": pub.hex(),
         "address": addr_of(pub).hex(),
         "note": "TRC 创世私钥。仅供本地开发，任何公开环境都不要使用。"}
    json.dump(d, open(KEY_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return priv.to_bytes(32, "big")


def enc_registry(pub33: bytes, stake: int) -> bytes:
    v = pub33 + u128(stake) + b"\x01" + u64(0) + b"\x00\x00" + u64(0) + u64(0)
    return v


class Node:
    def __init__(self):
        self.priv = load_or_create_key()
        self.pub = pub_compressed(int.from_bytes(self.priv, "big"))
        self.addr = addr_of(self.pub)
        self.accounts = {self.addr: [GENESIS_BALANCE, 0]}
        self.guardians = [{"slot": 0, "pub": self.pub.hex(), "stake": GENESIS_STAKE,
                           "status": "active", "endpoint": ""}]
        self.codes = {}          # addr_hex -> 合约字节码 hex
        self.storage = {}        # addr_hex -> {slot(str) -> value hex}（32 字节）
        self.blocks = []
        self.mempool = []
        self.paused = False
        self.exited = False
        self.stake = GENESIS_STAKE
        self.status = "active" 
        self.pause_after = 0
        self.pause_sig = ""
        self.misses = 0
        self.pending_since = 0
        self.now = lambda: int(time.time() * 1000)
        if not self._load():
            self._genesis()

    def _load(self):
        if not os.path.exists(CHAIN_FILE):
            return False
        try:
            d = json.load(open(CHAIN_FILE, encoding="utf-8"))
            self.blocks = d["blocks"]
            self.accounts = {bytes.fromhex(k): [v[0], v[1]] for k, v in d["accounts"].items()}
            self.guardians = d.get("guardians", self.guardians)
            self.codes = d.get("codes", {})
            self.storage = d.get("storage", {})
            self.exited = bool(d.get("exited", False))
            self.stake = int(d.get("stake", self.stake))
            return len(self.blocks) > 0
        except Exception:
            return False

    def save(self):
        d = {"blocks": self.blocks,
             "accounts": {k.hex(): [v[0], v[1]] for k, v in self.accounts.items()},
             "guardians": self.guardians, "exited": self.exited, "stake": self.stake,
             "codes": self.codes, "storage": self.storage}
        tmp = CHAIN_FILE + ".tmp"
        json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
        os.replace(tmp, CHAIN_FILE)

    # --- 树与根 ---
    def leaves(self):
        out = {}
        for a, (b, n) in self.accounts.items():
            code_hex = self.codes.get(a.hex(), "")
            if b == 0 and n == 0 and not code_hex:
                continue
            ch = keccak256(bytes.fromhex(code_hex)) if code_hex else ZERO32
            k = acct_key(a); out[k] = leaf_hash(k, enc_acct(b, n, ch))
        for addr_hex, slots in self.storage.items():
            a = bytes.fromhex(addr_hex)
            for slot_s, val_s in slots.items():
                k = H(b"\x02", a, int(slot_s).to_bytes(32, "big"))
                out[k] = leaf_hash(k, int(val_s, 16).to_bytes(32, "big"))
        return out

    def state_root(self):
        return smt_root(self.leaves())

    def registry_root(self):
        leaves = {}
        for g in self.guardians:
            if g.get("status") != "active":
                continue
            k = H(b"\x05", u32(g["slot"]))
            leaves[k] = leaf_hash(k, enc_registry(bytes.fromhex(g["pub"]), int(g["stake"])))
        return smt_root(leaves)

    def guardian_of(self, addr20: bytes):
        for g in self.guardians:
            if g.get("status") == "active" and addr_of(bytes.fromhex(g["pub"])) == addr20:
                return g
        return None

    def make_header(self, height, parent, tids, gas):
        return enc_header(1, CHAIN_ID, height, parent, height,
                          tx_root_of(tids), self.state_root(), self.registry_root(),
                          EMPTY_ROOT, gas, 0, 0)

    def _genesis(self):
        hdr = self.make_header(0, ZERO32, [], 0)
        bh = H(hdr)
        self.blocks.append({
            "header": {"version": 1, "chain_id": CHAIN_ID, "height": 0,
                       "parent_hash": "00" * 32, "tick": 0,
                       "tx_root": "00" * 32, "state_root": self.state_root().hex(),
                       "registry_root": self.registry_root().hex(),
                       "checkin_root": EMPTY_ROOT.hex(), "gas_used": 0,
                       "proposer_slot": 0, "round": 0},
            "hash": bh.hex(), "txs": [], "sig": sign(int.from_bytes(self.priv, "big"), H(b"TRC:BLK:", bh)).hex(),
            "seen_at": self.now()})

    def mine(self):
        if not self.mempool: return None
        pool = sorted(self.mempool, key=lambda t: (t["from"], t["nonce"]))
        gas, tids, included = 0, [], []
        for t in pool:
            if gas + GAS_TRANSFER > GAS_BLOCK: break
            frm = bytes.fromhex(t["from"])
            bal, non = self.accounts.get(frm, [0, 0])
            if t["nonce"] != non: continue
            if not self.verify_endorsement(t): continue   # §3.3：无背书交易不得入块
            if t.get("data"):
                if bal < int(t["gas_limit"]) * COEFFICIENT:
                    continue
                res = self.exec_contract(t)
                used = int(res["gas_used"])
                fee2 = used * COEFFICIENT
                if bal < fee2:
                    continue
                self.accounts[frm] = [bal - fee2, non + 1]
                gas += used
                tids.append(bytes.fromhex(t["txid"]))
                t["status"] = "success" if res["ok"] else "failed"
                t["gas_used"] = used
                t["error"] = res.get("error", "")
                t["logs"] = [{"data": l["data"].hex(),
                              "topics": [hex(x) for x in l["topics"]]} for l in res["logs"]]
                t["seen_at"] = self.now()
                included.append(t)
                continue
            fee = GAS_TRANSFER * COEFFICIENT
            if bal < fee: continue
            self.accounts[frm] = [bal - fee, non + 1]
            gas += GAS_TRANSFER
            tids.append(bytes.fromhex(t["txid"]))
            if bal - fee < t["amount"]:
                t["status"] = "failed"
            else:
                t["status"] = "success"
                self.accounts[frm] = [bal - fee - t["amount"], non + 1]
                dst = bytes.fromhex(t["to"])
                db, dn = self.accounts.get(dst, [0, 0])
                self.accounts[dst] = [db + t["amount"], dn]
            t["seen_at"] = self.now()
            included.append(t)
        if not included: return None
        parent = bytes.fromhex(self.blocks[-1]["hash"])
        height = len(self.blocks)
        hdr = self.make_header(height, parent, tids, gas)
        bh = H(hdr)
        blk = {"header": {"version": 1, "chain_id": CHAIN_ID, "height": height,
                          "parent_hash": parent.hex(), "tick": height,
                          "tx_root": tx_root_of(tids).hex(),
                          "state_root": self.state_root().hex(),
                          "registry_root": self.registry_root().hex(),
                          "checkin_root": EMPTY_ROOT.hex(), "gas_used": gas,
                          "proposer_slot": 0, "round": 0},
               "hash": bh.hex(), "txs": included,
               "sig": sign(int.from_bytes(self.priv, "big"), H(b"TRC:BLK:", bh)).hex(),
               "seen_at": self.now()}
        self.mempool = []
        self.blocks.append(blk)
        # 自暂停：声明之后还要出完这一块，才正式退出工作链路
        if self.pause_after and blk["header"]["height"] >= self.pause_after:
            self.paused = True
            self.pause_after = 0
        self.save()
        return blk

    # --- 背书人资格（§7.2、§3.3）：不是 active 守护者就不受理交易 ---
    def endorse_state(self):
        if self.exited:
            return "节点已退出守护，不再是背书人"
        if self.guardian_of(self.addr) is None:
            return "节点不在守护者名册，不能背书"
        return ""

    def endorse_capacity(self):
        g = self.guardian_of(self.addr)
        return int(g["stake"] * 9 // 10) if g else 0

    def contract_address(self, frm_b: bytes, nonce: int) -> bytes:
        """§3.3：to = H(from ‖ nonce)；用 keccak，与 EVM 地址同源。"""
        return keccak256(frm_b + u64(int(nonce)))[12:]

    def exec_contract(self, t):
        """执行部署或调用；状态只在成功时落盘。返回 {ok, gas_used, logs, error}。"""
        frm = bytes.fromhex(t["from"]); nonce = int(t["nonce"])
        to = bytes.fromhex(t["to"]); data = bytes.fromhex(t.get("data") or "")
        amount = int(t["amount"])
        if to == self.contract_address(frm, nonce) and to.hex() not in self.codes:
            ev = EVM(data, b"", address=to, caller=frm, value=amount,
                     storage={}, chain_id=CHAIN_ID, keccak=keccak256)
            r = ev.run()
            if not r["ok"]:
                return {"ok": False, "gas_used": DEPLOY_BASE + r["gas_used"],
                        "logs": [], "error": r["error"]}
            if len(r["output"]) > 24_576:
                return {"ok": False, "gas_used": DEPLOY_BASE + r["gas_used"],
                        "logs": [], "error": "code too large"}
            self.codes[to.hex()] = r["output"].hex()
            self.storage.setdefault(to.hex(), {})
            self.accounts.setdefault(to, [0, 1])
            return {"ok": True, "gas_used": DEPLOY_BASE + r["gas_used"],
                    "logs": r["logs"], "error": ""}
        if to.hex() in self.codes:
            st = {int(k): bytes.fromhex(v) for k, v in self.storage.get(to.hex(), {}).items()}
            ev = EVM(bytes.fromhex(self.codes[to.hex()]), data, address=to, caller=frm,
                     value=amount, storage=st, chain_id=CHAIN_ID, keccak=keccak256)
            r = ev.run()
            if r["ok"]:
                self.storage[to.hex()] = {str(k): v.hex() for k, v in st.items()}
            return {"ok": r["ok"], "gas_used": CALL_BASE + r["gas_used"],
                    "logs": r["logs"], "error": r["error"]}
        return {"ok": False, "gas_used": CALL_BASE, "logs": [], "error": "no code at address"}

    def endorse_digest(self, txid_b: bytes, amount, slot):
        """§3.9：sig_payload = SHA256("TRC:ENDR:" ‖ txid ‖ amount ‖ guardian_slot)"""
        return H(b"TRC:ENDR:", txid_b, u128(int(amount)), u32(int(slot)))

    def endorse_tx(self, t):
        g = self.guardian_of(self.addr)
        if g is None or self.exited or self.paused:
            return "节点当前不能背书"
        slot = int(g["slot"])
        if int(t["amount"]) > int(g["stake"] * 9 // 10):
            return "超出背书额度"
        ed = self.endorse_digest(bytes.fromhex(t["txid"]), int(t["amount"]), slot)
        t["guardian_slot"] = slot
        t["guardian_sig"] = sign(int.from_bytes(self.priv, "big"), ed).hex()
        return ""

    def verify_endorsement(self, t):
        try:
            slot = int(t["guardian_slot"])
            g = next((x for x in self.guardians if int(x["slot"]) == slot), None)
            if g is None or g.get("status") != "active":
                return False
            if int(t["amount"]) > int(g["stake"] * 9 // 10):
                return False
            ed = self.endorse_digest(bytes.fromhex(t["txid"]), int(t["amount"]), slot)
            pub = recover_sig(ed, unhex(t["guardian_sig"]))
            return pub is not None and pub == bytes.fromhex(g["pub"])
        except Exception:
            return False

    # --- 交易：节点只组摘要，签名由钱包给，节点绝不代签 ---
    def prepare(self, frm_hex, to_hex, amount, endorser="", data=""):
        reason = self.endorse_state()
        if reason:
            return {"error": reason, "endorser": eip55(self.addr), "can_endorse": False}
        if endorser and strip_addr(str(endorser)) != self.addr.hex():
            return {"error": "该背书人不在本节点：请连接到它的节点地址",
                    "endorser": eip55(self.addr)}
        amount = int(amount or 0)
        cap = self.endorse_capacity()
        if amount > cap:
            return {"error": "超出本节点背书额度：单笔上限 %s" % fmt_trc(cap),
                    "endorser": eip55(self.addr), "capacity": str(cap)}
        frm, to = strip_addr(frm_hex), strip_addr(to_hex)
        data_b = unhex(data) if data else b""
        try:
            frm_b = bytes.fromhex(frm)
            to_b = bytes.fromhex(to) if to else b""
        except ValueError:
            return {"error": "bad address"}
        if len(frm_b) != 20:
            return {"error": "bad address"}
        bal, non = self.accounts.get(frm_b, [0, 0])
        if data_b:
            if amount:
                return {"error": "合约交易的 amount 必须为 0"}
            if not to_b:
                to_b = self.contract_address(frm_b, non)
            if len(to_b) != 20:
                return {"error": "bad address"}
            to = to_b.hex()
            gl = CONTRACT_GAS
        else:
            if len(to_b) != 20:
                return {"error": "bad address"}
            gl = GAS_TRANSFER
        raw = enc_tx(1, CHAIN_ID, non, frm_b, to_b, amount, gl, COEFFICIENT, data_b)
        digest = H(b"TRC:TX:", raw)       # 签名域带前缀（§3.9）；txid 仍是 H(raw)
        typed = {
            "types": {
                "EIP712Domain": [
                    {"name": "name", "type": "string"},
                    {"name": "version", "type": "string"},
                    {"name": "chainId", "type": "uint256"},
                ],
                "Transfer": [
                    {"name": "from", "type": "address"},
                    {"name": "to", "type": "address"},
                    {"name": "amount", "type": "uint256"},
                    {"name": "nonce", "type": "uint64"},
                    {"name": "gasLimit", "type": "uint64"},
                    {"name": "gasPrice", "type": "uint256"},
                    {"name": "digest", "type": "bytes32"},
                    {"name": "displayAmount", "type": "string"},
                ],
            },
            "primaryType": "Transfer",
            "domain": {"name": "TRC", "version": "1", "chainId": CHAIN_ID},
            "message": {
                "from": "0x" + frm, "to": "0x" + to,
                "amount": str(amount), "nonce": non,
                "gasLimit": gl, "gasPrice": str(COEFFICIENT),
                "dataHash": "0x" + (keccak256(data_b).hex() if data_b else "00" * 32),
                "digest": "0x" + digest.hex(),
                "displayAmount": fmt_trc(amount),
            },
        }
        return {"from": frm, "to": to, "amount": amount, "nonce": non,
                "gas_limit": gl, "gas_price": COEFFICIENT,
                "data": data_b.hex(),
                "digest": digest.hex(),
                "endorser": eip55(self.addr),
                "endorser_slot": self.guardian_of(self.addr)["slot"],
                "capacity": str(cap),
                "sign_method": "eth_signTypedData_v4",
                "typed_data": typed,
                "sign_message": "0x" + digest.hex()}

    def apply_evm_tx(self, raw):
        """钱包原生发送：解 EVM 原始交易，映射成 TRC 转账，按固定费率收费。"""
        reason = self.endorse_state()
        if reason:
            return {"error": reason}
        try:
            frm_b, to_b, value, nonce, eth_hash = evm_decode(raw)
        except Exception as e:
            return {"error": "cannot decode evm tx: %s" % e}
        if not to_b or len(to_b) != 20:
            return {"error": "only plain transfers are supported (no contract creation)"}
        fee = GAS_TRANSFER * COEFFICIENT
        bal, non = self.accounts.get(frm_b, [0, 0])
        if nonce != non:
            return {"error": "nonce mismatch: expected %d, got %d" % (non, nonce)}
        if any(x["from"] == frm_b.hex() and x["nonce"] == nonce for x in self.mempool):
            return {"error": "nonce already pending"}
        if bal < fee:
            return {"error": "insufficient funds for fee"}
        raw_trc = enc_tx(1, CHAIN_ID, nonce, frm_b, to_b, value, GAS_TRANSFER, COEFFICIENT)
        t = {"txid": H(raw_trc).hex(), "from": frm_b.hex(), "to": to_b.hex(), "amount": value,
             "nonce": nonce, "gas_limit": GAS_TRANSFER, "gas_price": COEFFICIENT, "data": "",
             "sig": raw.hex(), "status": "pending", "seen_at": self.now(), "evm_hash": eth_hash}
        err = self.endorse_tx(t)
        if err:
            return {"error": err}
        if not self.verify_endorsement(t):
            return {"error": "背书签名自检失败"}
        self.mempool.append(t)
        print("[evm] accept %s -> %s" % (eth_hash, t["txid"]), flush=True)
        return {"eth_hash": "0x" + eth_hash, "txid": t["txid"]}

    def _find_evm(self, h):
        h = h.replace("0x", "").lower()
        for b in self.blocks:
            for i, t in enumerate(b["txs"]):
                if t.get("evm_hash") == h or t["txid"] == h:
                    return b, t, i
        return None, None, None

    def evm_receipt(self, h):
        b, t, i = self._find_evm(h)
        if not t:
            return None
        ok = t.get("status") == "success"
        return {"transactionHash": "0x" + t.get("evm_hash", t["txid"]),
                "blockNumber": hex(b["header"]["height"]), "blockHash": "0x" + b["hash"],
                "from": "0x" + t["from"], "to": "0x" + t["to"],
                "gasUsed": hex(t.get("gas_limit", GAS_TRANSFER)),
                "cumulativeGasUsed": hex(t.get("gas_limit", GAS_TRANSFER)),
                "effectiveGasPrice": hex(t.get("gas_price", COEFFICIENT)),
                "status": "0x1" if ok else "0x0", "logs": [], "logsBloom": "0x" + "0" * 512,
                "contractAddress": None, "transactionIndex": hex(i), "type": "0x0"}

    def evm_tx_by_hash(self, h):
        b, t, i = self._find_evm(h)
        if not t:
            return None
        return {"hash": "0x" + t.get("evm_hash", t["txid"]), "from": "0x" + t["from"],
                "to": "0x" + t["to"], "value": hex(t["amount"]), "nonce": hex(t["nonce"]),
                "gas": hex(t.get("gas_limit", GAS_TRANSFER)),
                "gasPrice": hex(t.get("gas_price", COEFFICIENT)),
                "input": "0x", "blockNumber": hex(b["header"]["height"]), "blockHash": "0x" + b["hash"],
                "transactionIndex": hex(i), "type": "0x0"}

    def check_sig(self, t):
        """只验签、不改状态：让页面在提交前就知道这份签名是不是这笔交易。"""
        try:
            frm, to = strip_addr(t["from"]), strip_addr(t["to"])
            amount, nonce = int(t["amount"]), int(t["nonce"])
            gl, gp = int(t["gas_limit"]), int(t["gas_price"])
            sig = unhex(t["sig"])
            frm_b, to_b = bytes.fromhex(frm), bytes.fromhex(to)
        except Exception:
            return {"ok": False, "reason": "bad tx"}
        raw = enc_tx(1, CHAIN_ID, nonce, frm_b, to_b, amount, gl, gp)
        digest = H(b"TRC:TX:", raw)
        cands = [
            ("eip712", eip712_transfer_hash(frm_b, to_b, amount, nonce, gl, gp, digest, fmt_trc(amount))),
            ("eip712-legacy", eip712_transfer_hash_legacy(frm_b, to_b, amount, nonce, gl, gp, digest)),
            ("personal", keccak256(b"\x19Ethereum Signed Message:\n32" + digest)),
        ]
        for name, h in cands:
            pub = recover_sig(h, sig)
            if pub is not None and addr_of(pub) == frm_b:
                return {"ok": True, "scheme": name,
                        "nonce_ok": nonce == self.accounts.get(frm_b, [0, 0])[1]}
        return {"ok": False, "reason": "signature does not match this transaction",
                "expected_from": "0x" + frm,
                "amount": str(amount), "nonce": nonce}

    def submit(self, t):
        reason = self.endorse_state()
        if reason:
            return {"error": reason}
        if t.get("endorser") and strip_addr(str(t["endorser"])) != self.addr.hex():
            return {"error": "该背书人由它的节点受理"}
        try:
            frm, to = strip_addr(t["from"]), strip_addr(t["to"])
            amount, nonce = int(t["amount"]), int(t["nonce"])
            gl, gp = int(t["gas_limit"]), int(t["gas_price"])
            sig = unhex(t["sig"])
            data_b = unhex(t.get("data") or "")
        except Exception:
            return {"error": "bad tx"}
        try:
            frm_b, to_b = bytes.fromhex(frm), bytes.fromhex(to)
        except ValueError:
            return {"error": "bad address"}
        if len(frm_b) != 20 or len(to_b) != 20:
            return {"error": "bad address"}
        want_gl = CONTRACT_GAS if data_b else GAS_TRANSFER
        if gl != want_gl or gp != COEFFICIENT:
            return {"error": "gas mismatch"}
        raw = enc_tx(1, CHAIN_ID, nonce, frm_b, to_b, amount, gl, gp, data_b)
        digest = H(b"TRC:TX:", raw)
        scheme = str(t.get("scheme") or "personal")
        # 依次尝试三种签名口径，任一能还原出 from 即算通过
        candidates = [
            ("eip712", eip712_transfer_hash(frm_b, to_b, amount, nonce, gl, gp, digest, fmt_trc(amount))),
            ("eip712-legacy", eip712_transfer_hash_legacy(frm_b, to_b, amount, nonce, gl, gp, digest)),
            ("personal", keccak256(b"\x19Ethereum Signed Message:\n32" + digest)),
        ]
        if scheme == "personal":
            candidates = candidates[2:] + candidates[:2]
        pub = None
        tried = []
        for _name, _h in candidates:
            _p = recover_sig(_h, sig)
            tried.append({"scheme": _name,
                          "recovered": ("0x" + addr_of(_p).hex()) if _p else None})
            if _p is not None and addr_of(_p) == frm_b:
                pub = _p
                break
        if pub is None:
            print("[verify] FAIL from=%s scheme=%s sig=%s tried=%s"
                  % ("0x" + frm, scheme, sig.hex(), tried), flush=True)
            print("[verify] digest=%s amount=%s nonce=%s gl=%s gp=%s"
                  % (digest.hex(), amount, nonce, gl, gp), flush=True)
            return {"error": "bad signature", "from": "0x" + frm, "tried": tried}
        print("[verify] OK from=%s scheme=%s sig=%s" % ("0x" + frm, scheme, sig.hex()), flush=True)
        if pub is None or addr_of(pub) != frm_b:
            return {"error": "bad signature"}
        bal, non = self.accounts.get(frm_b, [0, 0])
        if nonce != non:
            return {"error": "nonce mismatch: expected %d" % non}
        if any(x["from"] == frm and x["nonce"] == nonce for x in self.mempool):
            return {"error": "nonce already pending"}
        if bal < gl * gp:
            return {"error": "insufficient balance for fee"}
        t2 = {"txid": H(raw).hex(), "from": frm, "to": to, "amount": amount,
              "nonce": nonce, "gas_limit": gl, "gas_price": gp, "data": data_b.hex(),
              "sig": sig.hex(), "status": "pending", "seen_at": self.now()}
        err = self.endorse_tx(t2)
        if err:
            return {"error": err}
        if not self.verify_endorsement(t2):
            return {"error": "背书签名自检失败"}
        self.mempool.append(t2)
        return {"txid": t2["txid"], "nonce": nonce}

    # --- 守护者身份 ---
    def guardian_apply(self, pub_hex, endpoint, stake, sig_hex):
        try:
            pub = unhex(pub_hex)
            stake = int(stake)
            sig = unhex(sig_hex)
        except Exception:
            return {"ok": False, "reason": "参数格式不对"}
        if len(pub) != 33:
            return {"ok": False, "reason": "公钥必须是 33 字节压缩格式"}
        digest = H(b"TRC:APPLY:", pub, (endpoint or "").encode(), u64(stake))
        if verify_wallet(digest, sig) != pub:
            return {"ok": False, "reason": "申请人签名与公钥不符"}
        if any(g["pub"] == pub.hex() for g in self.guardians):
            return {"ok": False, "reason": "该公钥已在守护者名册中"}
        if stake < MIN_STAKE:
            return {"ok": False, "reason": "质押不足：最低 %d 个最小单位" % MIN_STAKE}
        ok, reason = probe_health(endpoint)
        if not ok:
            return {"ok": False, "reason": reason}
        slot = max([g["slot"] for g in self.guardians], default=-1) + 1
        inst = {"pub": pub.hex(), "slot": slot, "stake": stake, "endpoint": endpoint,
                "expire": self.blocks[-1]["header"]["height"] + ADMIT_TTL}
        idig = admit_digest(inst)
        isig = sign(int.from_bytes(self.priv, "big"), idig)
        return {"ok": True, "instruction": inst, "sig": isig.hex(),
                "note": "服务网络状况已核验；admit 上链后进入抽签名册"}

    def guardian_admit(self, inst, sig_hex):
        try:
            idig = admit_digest(inst)
            sig = unhex(sig_hex)
        except Exception:
            return {"error": "bad instruction"}
        signer = recover_sig(idig, sig)
        if signer is None or self.guardian_of(addr_of(signer)) is None:
            return {"error": "admission signature is not from an active guardian"}
        if self.blocks[-1]["header"]["height"] > int(inst.get("expire", 0)):
            return {"error": "admission instruction expired"}
        if any(g["slot"] == int(inst["slot"]) for g in self.guardians):
            return {"error": "slot already taken"}
        self.guardians.append({"slot": int(inst["slot"]), "pub": inst["pub"],
                               "stake": int(inst["stake"]), "status": "active",
                               "endpoint": inst.get("endpoint", "")})
        self.save()
        return {"ok": True, "slot": int(inst["slot"]),
                "registry_root": self.registry_root().hex()}


NODE = Node()


def eth_rpc(req):
    """最小 EVM 门面：只够钱包加链、显示链名与余额，不做交易转发。"""
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "invalid request"}}
    method = req.get("method", "")
    params = req.get("params") or []
    n = NODE
    head = n.blocks[-1]["header"]
    try:
        if method == "eth_chainId":
            res = hex(CHAIN_ID)
        elif method == "net_version":
            res = str(CHAIN_ID)
        elif method == "eth_blockNumber":
            res = hex(head["height"])
        elif method == "eth_gasPrice":
            res = hex(EVM_GAS_PRICE)
        elif method == "eth_maxPriorityFeePerGas":
            res = "0x0"
        elif method == "eth_estimateGas":
            res = hex(EVM_GAS)
        elif method == "eth_accounts":
            res = []
        elif method == "eth_getBalance":
            a = strip_addr(str(params[0] if params else ""))
            bal = n.accounts.get(bytes.fromhex(a), [0, 0])[0]
            res = hex(int(bal))
        elif method == "eth_getTransactionCount":
            a = strip_addr(str(params[0] if params else ""))
            non = n.accounts.get(bytes.fromhex(a), [0, 0])[1]
            res = hex(int(non))
        elif method == "eth_getCode":
            a = strip_addr(str(params[0] if params else ""))
            res = "0x" + n.codes.get(a, "")
        elif method == "eth_call":
            txo = (params[0] if params else {}) or {}
            to = strip_addr(str(txo.get("to", "")))
            code_hex = n.codes.get(to, "")
            if not code_hex:
                res = "0x"
            else:
                calldata = unhex(str(txo.get("data") or txo.get("input") or ""))
                caller_hex = strip_addr(str(txo.get("from", "")))
                caller = bytes.fromhex(caller_hex) if len(caller_hex) == 40 else b"\0" * 20
                st = {int(k): bytes.fromhex(v) for k, v in n.storage.get(to, {}).items()}
                ev = EVM(bytes.fromhex(code_hex), calldata, address=bytes.fromhex(to),
                         caller=caller, value=int(txo.get("value", 0) or 0), storage=st,
                         chain_id=CHAIN_ID, keccak=keccak256)
                r = ev.run()
                res = "0x" + (r["output"].hex() if r["ok"] else "")
        elif method == "eth_getBlockByNumber":
            res = {"number": hex(head["height"]), "hash": n.blocks[-1]["hash"],
                   "parentHash": head["parent_hash"], "gasUsed": hex(head["gas_used"]),
                   "gasLimit": hex(GAS_BLOCK), "transactions": []}
        elif method == "eth_sendRawTransaction":
            raw_hex = str(params[0] if params else "").replace("0x", "")
            out = n.apply_evm_tx(bytes.fromhex(raw_hex))
            if "error" in out:
                return {"jsonrpc": "2.0", "id": req.get("id"),
                        "error": {"code": -32000, "message": out["error"]}}
            res = out["eth_hash"]
        elif method == "eth_getTransactionReceipt":
            res = n.evm_receipt(str(params[0] if params else "").lower())
        elif method == "eth_getTransactionByHash":
            res = n.evm_tx_by_hash(str(params[0] if params else "").lower())
        else:
            return {"jsonrpc": "2.0", "id": req.get("id"),
                    "error": {"code": -32601, "message": "unsupported method: %s" % method}}
    except Exception as e:
        return {"jsonrpc": "2.0", "id": req.get("id"),
                "error": {"code": -32000, "message": str(e)}}
    return {"jsonrpc": "2.0", "id": req.get("id"), "result": res}


def jsonable(o):
    """超过 2^53 的整数转成字符串：JS 的 Number 装不下 10^27。"""
    if isinstance(o, dict):
        return {k: jsonable(v) for k, v in o.items()}
    if isinstance(o, list):
        return [jsonable(v) for v in o]
    if isinstance(o, int) and not isinstance(o, bool) and (o > 2 ** 53 or o < -(2 ** 53)):
        return str(o)
    return o


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.end_headers()
        self.wfile.write(data)

    FAVICON = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
               b'<rect width="64" height="64" rx="14" fill="#4f8cff"/>'
               b'<path d="M16 20h32v7H37v21h-10V27H16z" fill="#fff"/></svg>')

    def do_GET(self):
        if "?" in self.path:
            self.path = self.path.split("?", 1)[0]
        if self.path == "/favicon.svg":
            data = self.FAVICON
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if self.path in ("/health", "/", "/index.html"):
            return self._send(200, json.dumps(
                {"chain_id": CHAIN_ID, "height": NODE.blocks[-1]["header"]["height"],
                 "ok": True}))
        self._send(404, json.dumps({"error": "not found"}))

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.end_headers()

    def do_POST(self):
        if self.path == "/eth":
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n) or b"{}")
            with LOCK:
                # 钱包会发 JSON-RPC 批量请求（数组），必须逐条应答
                out = ([eth_rpc(r) for r in req] if isinstance(req, list)
                       else eth_rpc(req))
            return self._send(200, json.dumps(out, ensure_ascii=False))
        if self.path != "/rpc":
            return self._send(404, json.dumps({"error": "not found"}))
        n = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(n) or b"{}")
        with LOCK:
            out = self.rpc(req.get("method", ""), req.get("params", {}))
        self._send(200, json.dumps(jsonable(out), ensure_ascii=False))

    def log_message(self, *a):  # 静默
        pass

    def rpc(self, m, p):
        n = NODE
        head = n.blocks[-1]
        if m == "status":
            return {"chain_id": CHAIN_ID, "height": head["header"]["height"],
                    "hash": head["hash"], "state_root": head["header"]["state_root"],
                    "genesis": n.blocks[0]["hash"], "address": n.addr.hex(),
                    "pubkey": n.pub.hex(), "stake": GENESIS_STAKE,
                    "supply": TOTAL_SUPPLY, "coefficient": COEFFICIENT,
                    "gas_transfer": GAS_TRANSFER, "mempool": len(n.mempool),
                    "blocks": len(n.blocks), "accounts": len(n.accounts),
                    "paused": n.paused, "pause_after": n.pause_after,
                    "misses": n.misses, "tolerance_ms": TOLERANCE_MS,
                    "pending_since": n.pending_since, "now": n.now(),
                    "exited": n.exited, "stake": n.stake,
                    "produced": max(0, len(n.blocks) - 1),
                    "can_endorse": not n.endorse_state(),
                    "endorse_reason": n.endorse_state(),
                    "capacity": str(n.endorse_capacity()),
                    "recent_txs": sum(len(b["txs"]) for b in n.blocks[-10:]),
                    "endorsed_volume": sum(t["amount"] for b in n.blocks for t in b["txs"]),
                    "node_status": ("exited" if n.exited else "paused" if n.paused else "active")}
        if m == "blocks":
            return {"blocks": [{"height": b["header"]["height"], "hash": b["hash"],
                                "parent": b["header"]["parent_hash"],
                                "state_root": b["header"]["state_root"],
                                "txs": len(b["txs"]), "gas_used": b["header"]["gas_used"],
                                "seen_at": b["seen_at"]} for b in reversed(n.blocks)][:50]}
        if m == "block":
            q = str(p.get("q", ""))
            for b in n.blocks:
                if b["hash"] == q or str(b["header"]["height"]) == q:
                    return b
            return {"error": "block not found"}
        if m == "tx":
            q = str(p.get("q", ""))
            for b in n.blocks:
                for t in b["txs"]:
                    if t["txid"] == q:
                        return {"tx": t, "block": b["header"]["height"], "block_hash": b["hash"]}
            for t in n.mempool:
                if t["txid"] == q:
                    return {"tx": t, "block": None, "mempool": True}
            return {"error": "tx not found"}
        if m == "txs":
            out = []
            for b in reversed(n.blocks):
                for t in b["txs"]:
                    out.append({"txid": t["txid"], "from": t["from"], "to": t["to"],
                                "amount": t["amount"], "status": t["status"],
                                "height": b["header"]["height"], "seen_at": t["seen_at"]})
                    if len(out) >= 50: break
                if len(out) >= 50: break
            return {"txs": out}
        if m == "account":
            q = strip_addr(str(p.get("q", "")))
            try:
                a = bytes.fromhex(q)
            except ValueError:
                return {"error": "bad address"}
            bal, non = n.accounts.get(a, [0, 0])
            hist = []
            for b in reversed(n.blocks):
                for t in b["txs"]:
                    if t["from"] == q or t["to"] == q:
                        hist.append({"txid": t["txid"], "from": t["from"], "to": t["to"],
                                     "amount": t["amount"], "status": t["status"],
                                     "fee": int(t.get("gas_limit", GAS_TRANSFER)) * int(t.get("gas_price", COEFFICIENT)),
                                     "height": b["header"]["height"]})
            return {"address": q, "balance": bal, "nonce": non, "history": hist}
        if m == "send":
            return {"error": "节点不再代签用户交易：prepare 取摘要 → 钱包签名 → submit"}
        if m == "prepare":
            return n.prepare(str(p.get("from", "")), str(p.get("to", "")), p.get("amount", 0),
                             str(p.get("endorser", "")), str(p.get("data", "")))
        if m == "submit":
            return n.submit(p.get("tx") or {})
        if m == "check_sig":
            return n.check_sig(p.get("tx") or {})
        if m == "prepare_sign":
            kind = str(p.get("kind", ""))
            if kind not in ("pause", "resume", "stake", "exit", "join"):
                return {"error": "kind must be pause / resume / stake / exit / join"}
            h = n.blocks[-1]["header"]["height"]
            addr_hex = strip_addr(str(p.get("addr") or n.addr.hex()))
            pref = {"pause": b"TRC:PAUSE:", "resume": b"TRC:RESUME:",
                    "stake": b"TRC:STAKE:", "exit": b"TRC:EXIT:",
                    "join": b"TRC:JOIN:"}[kind]
            body = pref + h.to_bytes(8, "big") + bytes.fromhex(addr_hex)
            amount = int(p.get("amount", 0) or 0)
            if kind == "stake":
                body += amount.to_bytes(32, "big")
            digest = H(body)
            return {"kind": kind, "height": h, "addr": addr_hex, "amount": amount,
                    "digest": digest.hex(), "sign_message": "0x" + digest.hex()}
        if m == "contracts":
            return {"contracts": [{"address": a, "code_size": len(c) // 2,
                                   "slots": len(n.storage.get(a, {}))}
                                  for a, c in n.codes.items()]}
        if m == "contract":
            a = strip_addr(str(p.get("q", "")))
            code = n.codes.get(a)
            if code is None:
                return {"error": "contract not found"}
            return {"address": a, "code": code,
                    "storage": n.storage.get(a, {})}
        if m == "guardians":
            return {"guardians": [{"slot": g["slot"],
                                   "address": "0x" + addr_of(bytes.fromhex(g["pub"])).hex(),
                                   "stake": g["stake"], "status": g.get("status"),
                                   "endpoint": g.get("endpoint", "")} for g in n.guardians],
                    "registry_root": n.registry_root().hex(),
                    "min_stake": MIN_STAKE}
        if m == "apply":
            return n.guardian_apply(str(p.get("pub", "")), str(p.get("endpoint", "")),
                                    p.get("stake", 0), str(p.get("sig", "")))
        if m == "admit":
            return n.guardian_admit(p.get("instruction") or {}, str(p.get("sig", "")))
        if m in ("pause", "resume", "stake", "exit", "join"):
            if m == "pause" and n.paused:
                return {"error": "already paused"}
            if m == "pause" and n.pause_after:
                return {"error": "pause already pending"}
            h = n.blocks[-1]["header"]["height"]
            addr_hex = strip_addr(str(p.get("addr") or n.addr.hex()))
            try:
                addr_b = bytes.fromhex(addr_hex)
            except ValueError:
                return {"error": "bad address"}
            amount = int(p.get("amount", 0) or 0)
            pref = {"pause": b"TRC:PAUSE:", "resume": b"TRC:RESUME:",
                    "stake": b"TRC:STAKE:", "exit": b"TRC:EXIT:",
                    "join": b"TRC:JOIN:"}[m]
            body = pref + h.to_bytes(8, "big") + addr_b
            if m == "stake":
                body += amount.to_bytes(32, "big")
            digest = H(body)
            sig_hex = p.get("sig")
            if sig_hex:
                try:
                    sig = unhex(str(sig_hex))
                except ValueError:
                    return {"error": "bad signature"}
                pub = verify_wallet(digest, sig)     # 钱包 personal_sign
                signer_addr = addr_of(pub) if pub else None
            else:
                # 无签名时，只有本节点自身是守护者，才允许用节点密钥签这份声明
                if n.guardian_of(n.addr) is None:
                    return {"error": "本节点不是守护者，%s 必须由守护者钱包签名" % m}
                sig = sign(int.from_bytes(n.priv, "big"), digest)
                signer_addr = n.addr
            if signer_addr is None or signer_addr != addr_b:
                return {"error": "signature does not match address"}
            if n.guardian_of(addr_b) is None:
                return {"error": "%s 只接受守护者身份的签名" % m}
            if m == "pause":
                n.pause_sig = sig.hex()
                n.pause_after = h + 1      # 出完下一块才生效
                return {"ok": True, "effective_after_height": h + 1,
                        "sig": n.pause_sig, "guardian": addr_hex}
            if m == "resume":
                n.paused, n.pause_after, n.misses = False, 0, 0
                return {"ok": True, "guardian": addr_hex}
            if m == "stake":
                # amount 是"调整后的质押总量"，不是增量
                if amount < MIN_STAKE:
                    return {"error": "质押不得低于 %d" % MIN_STAKE}
                delta = amount - n.stake
                bal, non = n.accounts.get(addr_b, [0, 0])
                if delta > 0 and bal < delta:
                    return {"error": "余额不足以补足质押"}
                n.accounts[addr_b] = [bal - delta, non]
                n.stake = amount
                n.save()
                return {"ok": True, "stake": n.stake, "delta": delta, "guardian": addr_hex}
            if m == "join":
                if n.stake < MIN_STAKE:
                    return {"error": "质押不足 %d，请先质押" % MIN_STAKE}
                n.exited = False
                n.paused = False
                n.pause_after = 0
                n.misses = 0
                n.save()
                return {"ok": True, "status": "active", "guardian": addr_hex}
            # exit
            n.exited = True
            n.paused = True
            n.pause_after = 0
            n.save()
            return {"ok": True, "status": "exited", "guardian": addr_hex}
        if m == "progress":
            return {"height": head["header"]["height"], "mempool": len(n.mempool),
                    "tolerance_ms": TOLERANCE_MS, "pending_since": n.pending_since,
                    "misses": n.misses, "paused": n.paused}
        if m == "mine":
            b = n.mine()
            return {"error": "mempool empty"} if not b else {
                "height": b["header"]["height"], "hash": b["hash"], "txs": len(b["txs"])}
        return {"error": "unknown method"}


def auto_miner():
    """工作完成就出块：有交易就自动打包，不需要人按按钮。"""
    while True:
        time.sleep(1.0)
        with LOCK:
            n = NODE
            if n.paused or n.exited:
                continue
            if n.mempool:
                if not n.pending_since:
                    n.pending_since = n.now()
                n.mine()
                n.pending_since = 0


def main():
    port = int(os.environ.get("TRC_PORT", "8787"))
    host = os.environ.get("TRC_HOST", "127.0.0.1")
    print("TRC node")
    print("  chain_id :", CHAIN_ID)
    print("  genesis  :", NODE.blocks[0]["hash"])
    print("  address  :", eip55(NODE.addr))
    print("  guardian :", "yes (slot 0)" if NODE.guardian_of(NODE.addr) else "no")
    print("  registry :", NODE.registry_root().hex())
    print("  data     :", DATA_DIR)
    print("  listen   : http://%s:%d" % (host, port))
    threading.Thread(target=auto_miner, daemon=True).start()
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
