"""TRC EVM 子集（M4）：确定性指令集、gas 计量、合约间调用。

边界（白皮书 §4.11、§7.9）：
- 不用浮点、不读外部网络/文件，gas 只由本文件定义；
- 跨合约调用经 Host，所有状态写入进日记，失败按帧回滚；
- 区块时间由节点在出块时注入，不读服务器时间。

gas 口径（本实现的唯一来源，进测试向量前先定在这里）：
    1 / 指令；内存 3 / 32 字节；SSTORE 100；SLOAD 100；SHA3 30 + 6/32 字节
    BALANCE / EXTCODE* 100；CALL/DELEGATECALL/STATICCALL 700
    带 value 的 CALL 再 +9000；新建账户再 +25000；CREATE/CREATE2 32000
    LOG 375 + 375 × topic 数 + 8 × 字节数；SELFDESTRUCT 5000
"""
import hashlib
import struct

U256 = (1 << 256) - 1
MASK160 = (1 << 160) - 1
MAX_DEPTH = 64
MAX_CODE = 24576
MAX_OPS = 20_000_000
MAX_MEM = 1 << 20

# 预编译地址（EVM 标准 1..10 + TRC 的 PQVERIFY 0x100）
PRECOMPILES = {0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x100}

# ---------------- 预编译实现（ripemd160 / blake2f / modexp） ----------------

_RMD_R = [
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
    7, 4, 13, 1, 10, 6, 15, 3, 12, 0, 9, 5, 2, 14, 11, 8,
    3, 10, 14, 4, 9, 15, 8, 1, 2, 7, 0, 6, 13, 11, 5, 12,
    1, 9, 11, 10, 0, 8, 12, 4, 13, 3, 7, 15, 14, 5, 6, 2,
    4, 0, 5, 9, 7, 12, 2, 10, 14, 1, 3, 8, 11, 6, 15, 13]
_RMD_RR = [
    5, 14, 7, 0, 9, 2, 11, 4, 13, 6, 15, 8, 1, 10, 3, 12,
    6, 11, 3, 7, 0, 13, 5, 10, 14, 15, 8, 12, 4, 9, 1, 2,
    15, 5, 1, 3, 7, 14, 6, 9, 11, 8, 12, 2, 10, 0, 4, 13,
    8, 6, 4, 1, 3, 11, 15, 0, 5, 12, 2, 13, 9, 7, 10, 14,
    12, 15, 10, 4, 1, 5, 8, 7, 6, 2, 13, 14, 0, 3, 9, 11]
_RMD_S = [
    11, 14, 15, 12, 5, 8, 7, 9, 11, 13, 14, 15, 6, 7, 9, 8,
    7, 6, 8, 13, 11, 9, 7, 15, 7, 12, 15, 9, 11, 7, 13, 12,
    11, 13, 6, 7, 14, 9, 13, 15, 14, 8, 13, 6, 5, 12, 7, 5,
    11, 12, 14, 15, 14, 15, 9, 8, 9, 14, 5, 6, 8, 6, 5, 12,
    9, 15, 5, 11, 6, 8, 13, 12, 5, 12, 13, 14, 11, 8, 5, 6]
_RMD_SS = [
    8, 9, 9, 11, 13, 15, 15, 5, 7, 7, 8, 11, 14, 14, 12, 6,
    9, 13, 15, 7, 12, 8, 9, 11, 7, 7, 12, 7, 6, 15, 13, 11,
    9, 7, 15, 11, 8, 6, 6, 14, 12, 13, 5, 14, 13, 13, 7, 5,
    15, 5, 8, 11, 14, 14, 6, 14, 6, 9, 12, 9, 12, 5, 15, 8,
    8, 5, 12, 9, 12, 5, 14, 6, 8, 13, 6, 5, 15, 13, 11, 11]
_RMD_KL = [0x00000000, 0x5A827999, 0x6ED9EBA1, 0x8F1BBCDC, 0xA953FD4E]
_RMD_KR = [0x50A28BE6, 0x5C4DD124, 0x6D703EF3, 0x7A6D76E9, 0x00000000]


def _rotl32(x, n):
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF


def _ripemd160_py(data: bytes) -> bytes:
    def f1(x, y, z):
        return x ^ y ^ z

    def f2(x, y, z):
        return (x & y) | (~x & z)

    def f3(x, y, z):
        return (x | ~y) ^ z

    def f4(x, y, z):
        return (x & z) | (y & ~z)

    def f5(x, y, z):
        return x ^ (y | ~z)

    fl = [f1, f2, f3, f4, f5]
    h = [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0]
    msg = bytearray(data)
    bit_len = (len(data) * 8) & 0xFFFFFFFFFFFFFFFF
    msg.append(0x80)
    while len(msg) % 64 != 56:
        msg.append(0)
    msg += bit_len.to_bytes(8, "little")
    for off in range(0, len(msg), 64):
        x = [int.from_bytes(msg[off + 4 * i:off + 4 * i + 4], "little") for i in range(16)]
        al, bl, cl, dl, el = h
        ar, br, cr, dr, er = h
        for j in range(80):
            rnd = j // 16
            fl_j = fl[rnd]
            fr_j = fl[4 - rnd]
            t = (_rotl32((al + fl_j(bl, cl, dl) + x[_RMD_R[j]] + _RMD_KL[rnd]) & _M32,
                         _RMD_S[j]) + el) & _M32
            al, el, dl, cl, bl = el, dl, _rotl32(cl, 10), bl, t
            t = (_rotl32((ar + fr_j(br, cr, dr) + x[_RMD_RR[j]] + _RMD_KR[rnd]) & _M32,
                         _RMD_SS[j]) + er) & _M32
            ar, er, dr, cr, br = er, dr, _rotl32(cr, 10), br, t
        t = (h[1] + cl + dr) & _M32
        h[1] = (h[2] + dl + er) & _M32
        h[2] = (h[3] + el + ar) & _M32
        h[3] = (h[4] + al + br) & _M32
        h[4] = (h[0] + bl + cr) & _M32
        h[0] = t
    return b"".join(v.to_bytes(4, "little") for v in h)


def _ripemd160(data: bytes) -> bytes:
    try:
        return hashlib.new("ripemd160", data).digest()
    except (ValueError, TypeError):
        return _ripemd160_py(data)


_B2_SIGMA = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
    [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
    [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
    [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
    [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
    [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
    [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
    [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
    [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
    [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0]]
_B2_IV = [0x6A09E667F3BCC908, 0xBB67AE8584CAA73B, 0x3C6EF372FE94F82B, 0xA54FF53A5F1D36F1,
          0x510E527FADE682D1, 0x9B05688C2B3E6C1F, 0x1F83D9ABFB41BD6B, 0x5BE0CD19137E2179]
_M32 = 0xFFFFFFFF
_M64 = 0xFFFFFFFFFFFFFFFF


def _rotr64(x, n):
    return ((x >> n) | (x << (64 - n))) & _M64


def _b2_g(v, a, b, c, d, x, y):
    v[a] = (v[a] + v[b] + x) & _M64
    v[d] = _rotr64(v[d] ^ v[a], 32)
    v[c] = (v[c] + v[d]) & _M64
    v[b] = _rotr64(v[b] ^ v[c], 24)
    v[a] = (v[a] + v[b] + y) & _M64
    v[d] = _rotr64(v[d] ^ v[a], 16)
    v[c] = (v[c] + v[d]) & _M64
    v[b] = _rotr64(v[b] ^ v[c], 63)


def _blake2f(data: bytes):
    """EIP-152 BLAKE2 F 压缩函数；输入 213 字节，输出 64 字节。"""
    if len(data) != 213:
        return None
    rounds = int.from_bytes(data[0:4], "big")
    h = [int.from_bytes(data[4 + 8 * i:12 + 8 * i], "little") for i in range(8)]
    m = [int.from_bytes(data[68 + 8 * i:76 + 8 * i], "little") for i in range(16)]
    t0 = int.from_bytes(data[196:204], "little")
    t1 = int.from_bytes(data[204:212], "little")
    if data[212] not in (0, 1):
        return None
    v = h[:] + _B2_IV[:]
    v[12] ^= t0
    v[13] ^= t1
    if data[212]:
        v[14] ^= _M64
    for i in range(rounds):
        s = _B2_SIGMA[i % 10]
        _b2_g(v, 0, 4, 8, 12, m[s[0]], m[s[1]])
        _b2_g(v, 1, 5, 9, 13, m[s[2]], m[s[3]])
        _b2_g(v, 2, 6, 10, 14, m[s[4]], m[s[5]])
        _b2_g(v, 3, 7, 11, 15, m[s[6]], m[s[7]])
        _b2_g(v, 0, 5, 10, 15, m[s[8]], m[s[9]])
        _b2_g(v, 1, 6, 11, 12, m[s[10]], m[s[11]])
        _b2_g(v, 2, 7, 8, 13, m[s[12]], m[s[13]])
        _b2_g(v, 3, 4, 9, 14, m[s[14]], m[s[15]])
    out = []
    for i in range(8):
        out.append(((h[i] ^ v[i] ^ v[i + 8]) & _M64).to_bytes(8, "little"))
    return b"".join(out)


def _modexp(data: bytes) -> bytes:
    """EIP-198 MODEXP：三种长度各 32 字节，后接 base/exp/mod。"""
    if len(data) < 96:
        return b""
    blen = int.from_bytes(data[0:32], "big")
    elen = int.from_bytes(data[32:64], "big")
    mlen = int.from_bytes(data[64:96], "big")
    if blen > 1 << 20 or elen > 1 << 20 or mlen > 1 << 20:
        return None
    pos = 96
    base = int.from_bytes(data[pos:pos + blen], "big")
    pos += blen
    exp = int.from_bytes(data[pos:pos + elen], "big")
    pos += elen
    mod = int.from_bytes(data[pos:pos + mlen], "big")
    if mlen == 0:
        return b""
    if mod == 0:
        return bytes(mlen)
    return pow(base, exp, mod).to_bytes(mlen, "big")



def _u64(n):
    return struct.pack(">Q", int(n) & 0xFFFFFFFFFFFFFFFF)


class EVMError(Exception):
    """指令级异常：调用方按失败处理（不退整笔，只回滚这一帧）。"""


class Host:
    """状态宿主：代码、存储、余额、nonce，以及调用/创建。

    所有写操作先记日记；revert(snapshot) 精确回到快照。地址一律用 20 字节。
    """

    def __init__(self, codes, storage, accounts, keccak, *, chain_id=7001,
                 timestamp=0, number=0, coinbase=b"\0" * 20, gas_limit=30_000_000,
                 gas_price=0, origin=None, blockhash=None, pqverify=None):
        self.codes = {}
        for k, v in (codes or {}).items():
            a = bytes.fromhex(k) if isinstance(k, str) else bytes(k)
            self.codes[a] = bytes.fromhex(v) if isinstance(v, str) else bytes(v)
        self.storage = {}
        for k, v in (storage or {}).items():
            a = bytes.fromhex(k) if isinstance(k, str) else bytes(k)
            slots = {}
            for s, x in v.items():
                slots[int(s)] = int(x, 16) if isinstance(x, str) else int(x)
            self.storage[a] = slots
        self.accounts = {}
        for a, (b, n) in (accounts or {}).items():
            key = bytes.fromhex(a) if isinstance(a, str) else bytes(a)
            self.accounts[key] = [int(b), int(n)]
        self.keccak = keccak
        self.chain_id = chain_id
        self.timestamp = timestamp
        self.number = number
        self.coinbase = coinbase
        self.gas_limit = gas_limit
        self.gas_price = gas_price
        self.origin = origin
        self.blockhash = blockhash or (lambda n: b"\0" * 32)
        self.pqverify = pqverify
        self.transient = {}
        self.journal = []

    # --- 快照与回滚 ---
    # 每次写入都记一条「旧值」；快照就是 journal 的长度。这样嵌套调用里
    # 同一账户被跨快照写多次时，内层回滚也能精确还原（只记账户首次触碰是不够的）。
    def snapshot(self):
        return len(self.journal)

    def revert(self, idx):
        while len(self.journal) > idx:
            rec = self.journal.pop()
            kind = rec[0]
            if kind == "balance":
                self.accounts.setdefault(rec[1], [0, 0])[0] = rec[2]
            elif kind == "nonce":
                self.accounts.setdefault(rec[1], [0, 0])[1] = rec[2]
            elif kind == "code":
                a, prev = rec[1], rec[2]
                if prev is None:
                    self.codes.pop(a, None)
                else:
                    self.codes[a] = prev
            elif kind == "storage":
                a, slot, prev = rec[1], rec[2], rec[3]
                if prev is None:
                    self.storage.get(a, {}).pop(slot, None)
                else:
                    self.storage.setdefault(a, {})[slot] = prev
            elif kind == "transient":
                key, prev = rec[1], rec[2]
                if prev is None:
                    self.transient.pop(key, None)
                else:
                    self.transient[key] = prev
            else:  # account：销毁、或需要整账户还原
                a, acct, code, slots = rec[1], rec[2], rec[3], rec[4]
                if acct is None:
                    self.accounts.pop(a, None)
                else:
                    self.accounts[a] = list(acct)
                if code is None:
                    self.codes.pop(a, None)
                else:
                    self.codes[a] = code
                if slots is None:
                    self.storage.pop(a, None)
                else:
                    self.storage[a] = dict(slots)

    # --- 读 ---
    def get_code(self, a):
        return self.codes.get(a, b"")

    def code_size(self, a):
        return len(self.codes.get(a, b""))

    def account_exists(self, a):
        if a in self.accounts:
            b, n = self.accounts[a]
            if b or n:
                return True
        return a in self.codes or a in self.storage

    def balance(self, a):
        return self.accounts.get(a, [0, 0])[0]

    def nonce(self, a):
        return self.accounts.get(a, [0, 0])[1]

    def get_storage(self, a, slot):
        return self.storage.get(a, {}).get(int(slot), 0)

    # --- 写（每一笔都进日记，记旧值） ---
    def set_balance(self, a, v):
        self.journal.append(("balance", a, self.accounts.get(a, [0, 0])[0]))
        self.accounts.setdefault(a, [0, 0])[0] = int(v) & U256

    def set_nonce(self, a, v):
        self.journal.append(("nonce", a, self.accounts.get(a, [0, 0])[1]))
        self.accounts.setdefault(a, [0, 0])[1] = int(v) & U256

    def inc_nonce(self, a):
        self.set_nonce(a, self.nonce(a) + 1)

    def set_code(self, a, code):
        self.journal.append(("code", a, self.codes.get(a)))
        if code:
            self.codes[a] = bytes(code)
        else:
            self.codes.pop(a, None)
        self.accounts.setdefault(a, [0, 0])

    def set_storage(self, a, slot, val):
        slot = int(slot)
        prev = self.storage.get(a, {}).get(slot)
        self.journal.append(("storage", a, slot, prev))
        val = int(val) & U256
        if val:
            self.storage.setdefault(a, {})[slot] = val
        else:
            if a in self.storage:
                self.storage[a].pop(slot, None)

    # --- 瞬态存储（EIP-1153，交易内有效） ---
    def get_transient(self, a, slot):
        return self.transient.get((a, int(slot)), 0)

    def set_transient(self, a, slot, val):
        key = (a, int(slot))
        prev = self.transient.get(key)
        self.journal.append(("transient", key, prev))
        val = int(val) & U256
        if val:
            self.transient[key] = val
        else:
            self.transient.pop(key, None)

    def transfer(self, frm, to, value):
        if value == 0:
            return True
        if self.balance(frm) < value:
            return False
        self.set_balance(frm, self.balance(frm) - value)
        self.set_balance(to, self.balance(to) + value)
        return True

    def create_address(self, creator, nonce):
        """与节点 §3.3 同一派生：H(creator ‖ nonce)[12:]。"""
        return self.keccak(creator + _u64(nonce))[12:]

    def create2_address(self, creator, salt, init_code):
        return self.keccak(b"\xff" + creator + int(salt).to_bytes(32, "big")
                           + self.keccak(init_code))[12:]

    def destroy(self, a, beneficiary):
        rec = ("account", a,
               list(self.accounts[a]) if a in self.accounts else None,
               self.codes.get(a),
               dict(self.storage[a]) if a in self.storage else None)
        self.journal.append(rec)
        self.set_balance(beneficiary, self.balance(beneficiary) + self.balance(a))
        self.accounts.pop(a, None)
        self.codes.pop(a, None)
        self.storage.pop(a, None)


class EVM:
    def __init__(self, code, calldata=b"", address=b"\0" * 20, caller=b"\0" * 20,
                 value=0, storage=None, chain_id=7001, keccak=None, host=None,
                 depth=0, static=False, gas_price=0, origin=None, read_only=False):
        self.address = bytes(address)
        self.caller = bytes(caller)
        self.value = int(value)
        self.calldata = bytes(calldata)
        self.host = host
        if self.host is None:
            self.host = Host({self.address: code}, {self.address: storage or {}},
                             {}, keccak, chain_id=chain_id, gas_price=gas_price)
        self.code = self.host.get_code(self.address) if code is None else bytes(code)
        self.chain_id = self.host.chain_id
        self.keccak = self.host.keccak
        self.depth = depth
        self.static = static
        self.origin = origin if origin is not None else self.caller
        self.stack = []
        self.mem = bytearray()
        self.pc = 0
        self.gas = 0
        self.logs = []
        self.return_data = b""
        self.steps = 0

    # --- 基础 ---
    def _pop(self):
        if not self.stack:
            raise EVMError("stack underflow")
        return self.stack.pop()

    def _push(self, v):
        self.stack.append(int(v) & U256)
        if len(self.stack) > 1024:
            raise EVMError("stack overflow")

    def _mem_expand(self, end):
        if end > MAX_MEM:
            raise EVMError("memory too large")
        if end > len(self.mem):
            old = (len(self.mem) + 31) // 32
            words = (end + 31) // 32
            self.mem.extend(b"\0" * (words * 32 - len(self.mem)))
            self.gas += (words - old) * 3

    def _read(self, off, size):
        if size == 0:
            return b""
        off, size = int(off), int(size)
        self._mem_expand(off + size)
        return bytes(self.mem[off:off + size])

    def _write(self, off, data):
        if not data:
            return
        off = int(off)
        self._mem_expand(off + len(data))
        self.mem[off:off + len(data)] = data

    @staticmethod
    def _to_int(data):
        return int.from_bytes(data, "big") if data else 0

    @staticmethod
    def _signed(v):
        return v - (1 << 256) if v >> 255 else v

    # --- 调用与创建 ---
    def _call(self, kind, gas_req, to, value, in_off, in_len, out_off, out_len):
        self.gas += 700
        if kind == "call" and value:
            self.gas += 9000
            if not self.host.account_exists(to):
                self.gas += 25000
        if self.depth >= MAX_DEPTH:
            self.return_data = b""
            return 0
        if self.static and value:
            self.return_data = b""
            return 0
        to_int = int.from_bytes(to, "big")
        if to_int in PRECOMPILES:
            data = self._read(in_off, in_len) if in_len else b""
            if kind == "call" and value and not self.host.transfer(self.address, to, value):
                self.return_data = b""
                return 0
            out = self._precompile(to_int, data)
            if out is None:
                self.return_data = b""
                return 0
            self.return_data = out
            out_len = int(out_len)
            if out_len:
                self._write(out_off, out[:out_len].ljust(out_len, b"\0"))
            return 1
        # 快照必须在转 value 之前：调用失败时 value 也要一起回滚
        snap = self.host.snapshot()
        if value and not self.host.transfer(self.address, to, value):
            self.host.revert(snap)
            self.return_data = b""
            return 0
        data = self._read(in_off, in_len) if in_len else b""
        if kind == "delegatecall":
            addr, caller, val = self.address, self.caller, self.value
            code = self.host.get_code(to)
            static = self.static
        elif kind == "callcode":
            addr, caller, val, static = self.address, self.address, value, self.static
            code = self.host.get_code(to)
        elif kind == "staticcall":
            addr, caller, val, static = to, self.address, 0, True
            code = self.host.get_code(to)
        else:  # call
            addr, caller, val, static = to, self.address, value, self.static
            code = self.host.get_code(to)
        child = EVM(code, data, address=addr, caller=caller, value=val, host=self.host,
                    depth=self.depth + 1, static=static, gas_price=self.host.gas_price,
                    origin=self.origin)
        res = child.run()
        self.gas += res["gas_used"]
        self.return_data = res["output"] if res["ok"] else child.return_data
        if not res["ok"]:
            self.host.revert(snap)
            return 0
        out_len = int(out_len)
        if out_len:
            payload = res["output"][:out_len]
            self._write(out_off, payload.ljust(min(out_len, len(payload)), b"\0"))
        return 1

    def _precompile(self, addr, data):
        if addr == 0x01:                       # ecrecover 禁用（§3.9），返回 0
            self.gas += 3000
            return bytes(32)
        if addr == 0x02:                       # SHA-256
            self.gas += 60 + 12 * ((len(data) + 31) // 32)
            return hashlib.sha256(data).digest()
        if addr == 0x03:                       # RIPEMD-160
            self.gas += 600 + 120 * ((len(data) + 31) // 32)
            return b"\0" * 12 + _ripemd160(data)
        if addr == 0x04:                       # identity
            self.gas += 15 + 3 * ((len(data) + 31) // 32)
            return data
        if addr == 0x05:                       # MODEXP
            out = _modexp(data)
            if out is None:
                return None
            self.gas += 200
            return out
        if addr == 0x09:                       # BLAKE2F
            out = _blake2f(data)
            if out is None:
                return None
            self.gas += int.from_bytes(data[0:4], "big")
            return out
        if addr == 0x100:                      # PQVERIFY（§4.11）
            self.gas += 400
            return self._pqverify(data)
        return None                            # 0x06–0x08 / 0x0A 暂不支持

    def _pqverify(self, data):
        """id32[32] ‖ digest[32] ‖ sig_len u16 ‖ sig ‖ pubkey_len u16 ‖ pubkey。"""
        if len(data) < 66:
            return bytes(32)
        id32 = data[:32]
        digest = data[32:64]
        pos = 64
        slen = int.from_bytes(data[pos:pos + 2], "big")
        pos += 2
        sig = data[pos:pos + slen]
        pos += slen
        if len(data) < pos + 2:
            return bytes(32)
        plen = int.from_bytes(data[pos:pos + 2], "big")
        pos += 2
        pub = data[pos:pos + plen]
        cb = getattr(self.host, "pqverify", None)
        ok = bool(cb and cb(id32, digest, sig, pub))
        return (1 if ok else 0).to_bytes(32, "big")

    def _create(self, value, off, size, salt=None):
        self.gas += 32000
        if self.static:
            return 0
        if self.host.balance(self.address) < value:
            return 0
        init_code = self._read(off, size)
        nonce = self.host.nonce(self.address)
        if salt is None:
            addr = self.host.create_address(self.address, nonce)
        else:
            addr = self.host.create2_address(self.address, salt, init_code)
        self.host.inc_nonce(self.address)
        # EIP-684：只有 code 或 nonce 非空才算地址冲突；只有余额的地址仍可部署
        if self.host.get_code(addr) or self.host.nonce(addr) != 0:
            return 0
        snap = self.host.snapshot()
        if value and not self.host.transfer(self.address, addr, value):
            return 0
        child = EVM(init_code, b"", address=addr, caller=self.address, value=value,
                    host=self.host, depth=self.depth + 1, static=self.static,
                    gas_price=self.host.gas_price, origin=self.origin)
        res = child.run()
        self.gas += res["gas_used"]
        code = res["output"]
        if res["ok"] and len(code) > MAX_CODE:
            res = {"ok": False, "error": "code too large"}
        if not res["ok"]:
            self.host.revert(snap)
            self.return_data = child.return_data
            return 0
        self.host.set_code(addr, code)
        self.return_data = b""
        return int.from_bytes(addr, "big")

    # --- 主循环 ---
    def run(self):
        try:
            out = self._run()
            return out
        except Exception as e:
            return {"ok": False, "output": b"", "gas_used": self.gas + 1,
                    "logs": [], "error": str(e)}

    def _run(self):
        code = self.code
        while self.pc < len(code):
            self.steps += 1
            if self.steps > MAX_OPS:
                raise EVMError("too many steps")
            op = code[self.pc]
            self.pc += 1
            self.gas += 1

            if 0x60 <= op <= 0x7F:                       # PUSH1..32
                n = op - 0x5F
                self._push(self._to_int(code[self.pc:self.pc + n]))
                self.pc += n
                continue
            if 0x80 <= op <= 0x8F:                       # DUP1..16
                n = op - 0x7F
                if len(self.stack) < n:
                    raise EVMError("stack underflow")
                self._push(self.stack[-n])
                continue
            if 0x90 <= op <= 0x9F:                       # SWAP1..16
                n = op - 0x8F
                if len(self.stack) < n + 1:
                    raise EVMError("stack underflow")
                self.stack[-1], self.stack[-1 - n] = self.stack[-1 - n], self.stack[-1]
                continue

            if op == 0x00:                               # STOP
                break
            elif op == 0x01:
                self._push(self._pop() + self._pop())
            elif op == 0x02:
                self._push(self._pop() * self._pop())
            elif op == 0x03:
                a, b = self._pop(), self._pop()
                self._push(a - b)
            elif op == 0x04:
                a, b = self._pop(), self._pop()
                self._push(0 if b == 0 else a // b)
            elif op == 0x05:                             # SDIV
                a, b = self._signed(self._pop()), self._signed(self._pop())
                if b == 0:
                    self._push(0)
                else:
                    q = abs(a) // abs(b)
                    self._push(-q if (a < 0) != (b < 0) else q)
            elif op == 0x06:
                a, b = self._pop(), self._pop()
                self._push(0 if b == 0 else a % b)
            elif op == 0x07:                             # SMOD
                a, b = self._signed(self._pop()), self._signed(self._pop())
                if b == 0:
                    self._push(0)
                else:
                    m = abs(a) % abs(b)
                    self._push(-m if a < 0 else m)
            elif op == 0x08:                             # ADDMOD
                a, b, n = self._pop(), self._pop(), self._pop()
                self._push(0 if n == 0 else (a + b) % n)
            elif op == 0x09:                             # MULMOD
                a, b, n = self._pop(), self._pop(), self._pop()
                self._push(0 if n == 0 else (a * b) % n)
            elif op == 0x0A:                             # EXP
                base, exp = self._pop(), self._pop()
                self.gas += 10 + 50 * ((exp.bit_length() + 7) // 8)
                self._push(pow(base, exp, 1 << 256))
            elif op == 0x0B:                             # SIGNEXTEND
                b, x = self._pop(), self._pop()
                if b < 31:
                    bits = (b + 1) * 8
                    sign = 1 << (bits - 1)
                    mask = (1 << bits) - 1
                    x &= mask
                    self._push(x - (1 << bits) if x & sign else x)
                else:
                    self._push(x)
            elif op == 0x10:
                a, b = self._pop(), self._pop()
                self._push(1 if a < b else 0)
            elif op == 0x11:
                a, b = self._pop(), self._pop()
                self._push(1 if a > b else 0)
            elif op == 0x12:
                a, b = self._signed(self._pop()), self._signed(self._pop())
                self._push(1 if a < b else 0)
            elif op == 0x13:
                a, b = self._signed(self._pop()), self._signed(self._pop())
                self._push(1 if a > b else 0)
            elif op == 0x14:
                self._push(1 if self._pop() == self._pop() else 0)
            elif op == 0x15:
                self._push(1 if self._pop() == 0 else 0)
            elif op == 0x16:
                self._push(self._pop() & self._pop())
            elif op == 0x17:
                self._push(self._pop() | self._pop())
            elif op == 0x18:
                self._push(self._pop() ^ self._pop())
            elif op == 0x19:
                self._push(~self._pop())
            elif op == 0x1A:                             # BYTE
                i, v = self._pop(), self._pop()
                self._push((v >> (248 - 8 * i)) & 0xFF if i < 32 else 0)
            elif op == 0x1B:
                s, v = self._pop(), self._pop()
                self._push(v << s if s < 256 else 0)
            elif op == 0x1C:
                s, v = self._pop(), self._pop()
                self._push(v >> s if s < 256 else 0)
            elif op == 0x1D:
                s, v = self._pop(), self._pop()
                sv = self._signed(v)
                self._push((sv >> s) if s < 256 else (0 if sv >= 0 else U256))
            elif op == 0x20:                             # KECCAK256
                off, size = self._pop(), self._pop()
                self.gas += 30 + 6 * ((int(size) + 31) // 32)
                self._push(self._to_int(self.keccak(self._read(off, size))))
            elif op == 0x30:
                self._push(self._to_int(self.address))
            elif op == 0x31:                             # BALANCE
                self.gas += 100
                self._push(self.host.balance(self._addr(self._pop())))
            elif op == 0x32:
                self._push(self._to_int(self.origin))
            elif op == 0x33:
                self._push(self._to_int(self.caller))
            elif op == 0x34:
                self._push(self.value)
            elif op == 0x35:
                off = self._pop()
                self._push(self._to_int(self.calldata[off:off + 32].ljust(32, b"\0")))
            elif op == 0x36:
                self._push(len(self.calldata))
            elif op == 0x37:                             # CALLDATACOPY
                d, s, n = self._pop(), self._pop(), self._pop()
                self._write(d, self.calldata[s:s + n].ljust(n, b"\0"))
            elif op == 0x38:
                self._push(len(self.code))
            elif op == 0x39:                             # CODECOPY
                d, s, n = self._pop(), self._pop(), self._pop()
                self._write(d, self.code[s:s + n].ljust(n, b"\0"))
            elif op == 0x3A:
                self._push(self.host.gas_price)
            elif op == 0x3B:                             # EXTCODESIZE
                self.gas += 100
                self._push(self.host.code_size(self._addr(self._pop())))
            elif op == 0x3C:                             # EXTCODECOPY
                a, d, s, n = self._pop(), self._pop(), self._pop(), self._pop()
                self.gas += 100 + 3 * ((int(n) + 31) // 32)
                ext = self.host.get_code(self._addr(a))
                self._write(d, ext[s:s + n].ljust(n, b"\0"))
            elif op == 0x3D:
                self._push(len(self.return_data))
            elif op == 0x3E:                             # RETURNDATACOPY
                d, s, n = self._pop(), self._pop(), self._pop()
                if s + n > len(self.return_data):
                    raise EVMError("returndata out of bounds")
                self._write(d, self.return_data[s:s + n])
            elif op == 0x3F:                             # EXTCODEHASH
                self.gas += 100
                a = self._addr(self._pop())
                if not self.host.account_exists(a):
                    self._push(0)
                else:
                    self._push(self._to_int(self.keccak(self.host.get_code(a))))
            elif op == 0x40:                             # BLOCKHASH
                self._push(self._to_int(self.host.blockhash(int(self._pop()))))
            elif op == 0x41:
                self._push(self._to_int(self.host.coinbase))
            elif op == 0x42:
                self._push(self.host.timestamp)
            elif op == 0x43:
                self._push(self.host.number)
            elif op == 0x44:
                self._push(0)
            elif op == 0x45:
                self._push(self.host.gas_limit)
            elif op == 0x46:
                self._push(self.chain_id)
            elif op == 0x47:                             # SELFBALANCE
                self._push(self.host.balance(self.address))
            elif op == 0x48:
                self._push(0)
            elif op == 0x49:                             # BLOBHASH（无 blob，返回 0）
                self._pop()
                self._push(0)
            elif op == 0x4A:                             # BLOBBASEFEE
                self._push(0)
            elif op == 0x50:
                self._pop()
            elif op == 0x51:
                off = self._pop()
                self._push(self._to_int(self._read(off, 32)))
            elif op == 0x52:
                off, val = self._pop(), self._pop()
                self._write(off, val.to_bytes(32, "big"))
            elif op == 0x53:
                off, val = self._pop(), self._pop()
                self._write(off, bytes([val & 0xFF]))
            elif op == 0x54:                             # SLOAD
                self.gas += 100
                self._push(self.host.get_storage(self.address, self._pop()))
            elif op == 0x55:                             # SSTORE
                if self.static:
                    raise EVMError("sstore in static")
                slot, val = self._pop(), self._pop()
                self.gas += 100
                self.host.set_storage(self.address, slot, val)
            elif op == 0x56:
                dest = self._pop()
                self._jump(dest)
            elif op == 0x57:
                dest, cond = self._pop(), self._pop()
                if cond:
                    self._jump(dest)
            elif op == 0x58:
                self._push(self.pc - 1)
            elif op == 0x59:
                self._push(len(self.mem))
            elif op == 0x5A:
                self._push(max(0, 10 ** 9 - self.gas))
            elif op == 0x5B:
                pass
            elif op == 0x5C:                             # TLOAD
                self.gas += 100
                self._push(self.host.get_transient(self.address, self._pop()))
            elif op == 0x5D:                             # TSTORE
                if self.static:
                    raise EVMError("tstore in static")
                self.gas += 100
                slot, val = self._pop(), self._pop()
                self.host.set_transient(self.address, slot, val)
            elif op == 0x5E:                             # MCOPY
                d, s, n = int(self._pop()), int(self._pop()), int(self._pop())
                self.gas += 3 + 3 * ((n + 31) // 32)
                self._mem_expand(max(d + n, s + n))
                src = bytes(self.mem[s:s + n])
                if len(src) < n:
                    src = src.ljust(n, b"\0")
                self.mem[d:d + n] = src
            elif op == 0x5F:
                self._push(0)
            elif 0xA0 <= op <= 0xA4:                     # LOG0..4
                if self.static:
                    raise EVMError("log in static")
                off, size = self._pop(), self._pop()
                topics = [self._pop() for _ in range(op - 0xA0)]
                data = self._read(off, size)
                self.gas += 375 + 375 * len(topics) + 8 * len(data)
                self.logs.append({"data": data, "topics": topics})
            elif op == 0xF0:                             # CREATE
                value, off, size = self._pop(), self._pop(), self._pop()
                self._push(self._create(value, off, size))
            elif op == 0xF1:                             # CALL
                g, to, value, io, il, oo, ol = [self._pop() for _ in range(7)]
                self._push(self._call("call", g, self._addr(to), value, io, il, oo, ol))
            elif op == 0xF2:                             # CALLCODE
                g, to, value, io, il, oo, ol = [self._pop() for _ in range(7)]
                self._push(self._call("callcode", g, self._addr(to), value, io, il, oo, ol))
            elif op == 0xF3:                             # RETURN
                off, size = self._pop(), self._pop()
                self.return_data = self._read(off, size)
                return self._done(True)
            elif op == 0xF4:                             # DELEGATECALL
                g, to, io, il, oo, ol = [self._pop() for _ in range(6)]
                self._push(self._call("delegatecall", g, self._addr(to), 0, io, il, oo, ol))
            elif op == 0xF5:                             # CREATE2
                value, off, size, salt = self._pop(), self._pop(), self._pop(), self._pop()
                self._push(self._create(value, off, size, salt))
            elif op == 0xFA:                             # STATICCALL
                g, to, io, il, oo, ol = [self._pop() for _ in range(6)]
                self._push(self._call("staticcall", g, self._addr(to), 0, io, il, oo, ol))
            elif op == 0xFD:                             # REVERT
                off, size = self._pop(), self._pop()
                self.return_data = self._read(off, size)
                return self._done(False)
            elif op == 0xFE:
                raise EVMError("invalid opcode")
            elif op == 0xFF:                             # SELFDESTRUCT
                if self.static:
                    raise EVMError("selfdestruct in static")
                self.gas += 5000
                benef = self._addr(self._pop())
                self.host.destroy(self.address, benef)
                return self._done(True)
            else:
                raise EVMError("unsupported opcode 0x%02x" % op)
        return self._done(True)

    def _jump(self, dest):
        if dest >= len(self.code) or self.code[dest] != 0x5B:
            raise EVMError("bad jump")
        self.pc = dest

    @staticmethod
    def _addr(v):
        return int(v).to_bytes(20, "big")

    def _done(self, ok):
        return {"ok": ok, "output": self.return_data, "gas_used": self.gas,
                "logs": self.logs, "error": "" if ok else "revert"}
