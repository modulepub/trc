"""ML-DSA-65（NIST FIPS 204）纯 Python 参考实现。

只实现 TRC v4.4 用到的那一档：ML-DSA-65，纯模式（domain separator 0），
支持上下文串（context string）。签名默认确定性（rnd = 0^32），与
docs/共识算法/TRC-v4.4.md §3.9 和 refimpl/pq_vectors.json 对齐。

参数（FIPS 204 表 2，ML-DSA-65）：
    q = 8380417, n = 256, d = 13, k = 6, l = 5
    eta = 4, tau = 49, beta = 196
    gamma1 = 2^19, gamma2 = (q-1)/32, omega = 55
    pk = 1952 B, sk = 4032 B, sig = 3309 B

实现刻意不追求速度：所有模运算走 Python 整数，NTT 用普通（非 Montgomery）
域，正确性优先。参考机上一次验签约几十毫秒，够自检与开发节点用；生产节点
应换成 FIPS 204 的 C 实现（OpenSSL 4.x）。
"""

import hashlib

Q = 8380417
N = 256
D = 13
K = 6
L = 5
ETA = 4
TAU = 49
BETA = 196
GAMMA1 = 1 << 19
GAMMA2 = (Q - 1) // 32
OMEGA = 55

SEED_BYTES = 32
TR_BYTES = 64
RND_BYTES = 32
CTILDE_BYTES = 48                       # lambda/4, lambda = 192

POLYETA_BYTES = 128                     # eta = 4 -> 4 bit
POLYT1_BYTES = 320                      # 10 bit
POLYT0_BYTES = 416                      # 13 bit
POLYZ_BYTES = 640                       # 20 bit
POLYW1_BYTES = 128                      # 4 bit: w1 in [0, 15]
POLYVECH_BYTES = OMEGA + K              # 61

PK_BYTES = SEED_BYTES + K * POLYT1_BYTES            # 1952
SK_BYTES = (2 * SEED_BYTES + TR_BYTES
            + L * POLYETA_BYTES + K * POLYETA_BYTES
            + K * POLYT0_BYTES)                     # 4032
SIG_BYTES = CTILDE_BYTES + L * POLYZ_BYTES + POLYVECH_BYTES   # 3309

CTX_MAX = 255


# ---------------------------------------------------------------- 基础工具

def _shake256(data: bytes, n: int) -> bytes:
    return hashlib.shake_256(data).digest(n)


def _shake128(data: bytes, n: int) -> bytes:
    return hashlib.shake_128(data).digest(n)


def _bitrev8(i: int) -> int:
    r = 0
    for b in range(8):
        r = (r << 1) | ((i >> b) & 1)
    return r


# 普通域的 256 次本原单位根表：zetas[i] = 1753^bitrev8(i)
ZETAS = [pow(1753, _bitrev8(i), Q) for i in range(256)]
_INV_N = pow(N, -1, Q)


def _ntt(a):
    a = [x % Q for x in a]
    k = 0
    length = 128
    while length > 0:
        start = 0
        while start < N:
            k += 1
            zeta = ZETAS[k]
            for j in range(start, start + length):
                t = zeta * a[j + length] % Q
                a[j + length] = (a[j] - t) % Q
                a[j] = (a[j] + t) % Q
            start += 2 * length
        length >>= 1
    return a


def _inv_ntt(a):
    a = [x % Q for x in a]
    k = 256
    length = 1
    while length < N:
        start = 0
        while start < N:
            k -= 1
            zeta = (-ZETAS[k]) % Q
            for j in range(start, start + length):
                t = a[j]
                a[j] = (t + a[j + length]) % Q
                a[j + length] = zeta * (t - a[j + length]) % Q
            start += 2 * length
        length <<= 1
    return [x * _INV_N % Q for x in a]


def _pointwise(a, b):
    return [(x * y) % Q for x, y in zip(a, b)]


def _centered(x: int) -> int:
    """把 [0, q) 映射到对称区间 (-q/2, q/2]。"""
    x %= Q
    return x - Q if x > (Q - 1) // 2 else x


def _max_abs(poly) -> int:
    return max(abs(_centered(x)) for x in poly)


def _pack_bits(values, bits: int) -> bytes:
    """低位在前、定宽拼接；与 FIPS 204 各 pack 函数一致。"""
    acc = 0
    nbits = 0
    out = bytearray()
    for v in values:
        acc |= int(v) << nbits
        nbits += bits
        while nbits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nbits -= 8
    if nbits:
        out.append(acc & 0xFF)
    return bytes(out)


def _unpack_bits(data: bytes, count: int, bits: int):
    acc = 0
    nbits = 0
    pos = 0
    out = []
    mask = (1 << bits) - 1
    while len(out) < count:
        while nbits < bits:
            acc |= data[pos] << nbits
            pos += 1
            nbits += 8
        out.append(acc & mask)
        acc >>= bits
        nbits -= bits
    return out


# ---------------------------------------------------------------- 采样

def _expand_a(rho: bytes):
    """Â[i][j] <- RejNTTPoly(rho || j || i)：直接采样成 NTT 域系数。

    注意是 SHAKE128，而且不再做 NTT——FIPS 204 的 Â 本身就是 NTT 域。
    """
    mat = []
    for i in range(K):
        row = []
        for j in range(L):
            stream = _shake128(rho + bytes([j, i]), 168 * 30)
            poly = []
            pos = 0
            while len(poly) < N:
                t = stream[pos] | (stream[pos + 1] << 8) | (stream[pos + 2] << 16)
                pos += 3
                t &= 0x7FFFFF
                if t < Q:
                    poly.append(t)
            row.append(poly)
        mat.append(row)
    return mat


def _expand_s(rhoprime: bytes):
    """s1 || s2 <- ExpandS：逐 nibble 拒绝采样，取值范围 [-eta, eta]。"""
    polys = []
    for r in range(L + K):
        stream = _shake256(rhoprime + bytes([r & 0xFF, r >> 8]), 168 * 16)
        poly = []
        for byte in stream:
            for nib in (byte & 0x0F, byte >> 4):
                if nib < 2 * ETA + 1:
                    poly.append(ETA - nib)
                    if len(poly) == N:
                        break
            if len(poly) == N:
                break
        polys.append(poly)
    return polys


def _expand_mask(rhoprime: bytes, kappa: int):
    """y <- ExpandMask：每个多项式 640 字节，系数在 [-gamma1+1, gamma1]。"""
    vec = []
    for r in range(L):
        cnt = kappa + r
        stream = _shake256(rhoprime + bytes([cnt & 0xFF, (cnt >> 8) & 0xFF]), POLYZ_BYTES)
        poly = []
        for i in range(N // 2):
            b = stream[5 * i:5 * i + 5]
            v0 = b[0] | (b[1] << 8) | ((b[2] & 0x0F) << 16)
            v1 = (b[2] >> 4) | (b[3] << 4) | (b[4] << 12)
            poly.append(GAMMA1 - (v0 & 0xFFFFF))
            poly.append(GAMMA1 - (v1 & 0xFFFFF))
        vec.append(poly)
    return vec


def _sample_in_ball(ctilde: bytes):
    """c <- SampleInBall：tau 个 ±1，位置由拒绝采样决定。"""
    stream = _shake256(ctilde, 8 + 168)
    signs = int.from_bytes(stream[:8], "little")
    pos = 8
    c = [0] * N
    for i in range(N - TAU, N):
        while True:
            b = stream[pos]
            pos += 1
            if b <= i:
                break
        c[i] = c[b]
        c[b] = -1 if (signs & 1) else 1
        signs >>= 1
    return c


# ---------------------------------------------------------------- 舍入

def _power2round(a: int):
    """Power2Round：a = a1 * 2^d + a0，a0 in (-2^(d-1), 2^(d-1)]。"""
    a1 = (a + (1 << (D - 1)) - 1) >> D
    a0 = a - (a1 << D)
    return a1, a0


def _decompose(a: int):
    """Decompose：a = a1 * 2*gamma2 + a0，a0 in (-gamma2, gamma2]。"""
    a1 = (a + 127) >> 7
    a1 = (a1 * 1025 + (1 << 21)) >> 22
    a1 &= 15
    a0 = a - a1 * 2 * GAMMA2
    if a0 > (Q - 1) // 2:
        a0 -= Q
    return a0, a1


def _high_bits(a: int) -> int:
    return _decompose(a)[1]


def _low_bits(a: int) -> int:
    return _decompose(a)[0]


def _make_hint(z: int, r: int) -> int:
    return 1 if _high_bits(r % Q) != _high_bits((r + z) % Q) else 0


def _use_hint(h: int, r: int) -> int:
    r0, r1 = _decompose(r % Q)
    if h == 0:
        return r1
    if r0 > 0:
        return (r1 + 1) % 16
    return (r1 - 1) % 16


# ---------------------------------------------------------------- 打包

def _pack_eta(poly) -> bytes:
    return _pack_bits([(ETA - x) % (2 * ETA + 1) for x in poly], 4)


def _unpack_eta(data: bytes):
    return [ETA - x for x in _unpack_bits(data, N, 4)]


def _pack_t1(poly) -> bytes:
    return _pack_bits(poly, 10)


def _unpack_t1(data: bytes):
    return _unpack_bits(data, N, 10)


def _pack_t0(poly) -> bytes:
    return _pack_bits([(1 << (D - 1)) - x for x in poly], D)


def _unpack_t0(data: bytes):
    return [(1 << (D - 1)) - x for x in _unpack_bits(data, N, D)]


def _pack_z(poly) -> bytes:
    return _pack_bits([GAMMA1 - x for x in poly], 20)


def _unpack_z(data: bytes):
    return [GAMMA1 - x for x in _unpack_bits(data, N, 20)]


def _pack_w1(w1) -> bytes:
    out = bytearray()
    for poly in w1:
        for i in range(0, N, 2):
            out.append((poly[i] & 0x0F) | ((poly[i + 1] & 0x0F) << 4))
    return bytes(out)


def _pack_hints(hint) -> bytes:
    """omega + k 字节：前 omega 字节是索引，后 k 字节是每个多项式的计数。"""
    out = bytearray(POLYVECH_BYTES)
    k = 0
    for i in range(K):
        for j in range(N):
            if hint[i][j]:
                out[k] = j
                k += 1
        out[OMEGA + i] = k
    return bytes(out)


def _unpack_hints(data: bytes):
    if len(data) != POLYVECH_BYTES:
        raise ValueError("hint 长度错误")
    idx = 0
    hint = []
    for i in range(K):
        count = data[OMEGA + i]
        if count < idx or count > OMEGA:
            raise ValueError("hint 计数非法")
        poly = [0] * N
        for j in range(idx, count):
            if j > idx and data[j] <= data[j - 1]:
                raise ValueError("hint 索引未递增")
            poly[data[j]] = 1
        hint.append(poly)
        idx = count
    for j in range(idx, OMEGA):
        if data[j] != 0:
            raise ValueError("hint 尾部非零")
    return hint


# ---------------------------------------------------------------- 密钥编解码

def _pk_encode(rho: bytes, t1) -> bytes:
    return rho + b"".join(_pack_t1(p) for p in t1)


def _pk_decode(pk: bytes):
    if len(pk) != PK_BYTES:
        raise ValueError("公钥长度错误")
    rho = pk[:SEED_BYTES]
    t1 = [_unpack_t1(pk[SEED_BYTES + i * POLYT1_BYTES: SEED_BYTES + (i + 1) * POLYT1_BYTES])
          for i in range(K)]
    return rho, t1


def _sk_encode(rho: bytes, key: bytes, tr: bytes, s1, s2, t0) -> bytes:
    out = bytearray()
    out += rho + key + tr
    for p in s1:
        out += _pack_eta(p)
    for p in s2:
        out += _pack_eta(p)
    for p in t0:
        out += _pack_t0(p)
    return bytes(out)


def _sk_decode(sk: bytes):
    if len(sk) != SK_BYTES:
        raise ValueError("私钥长度错误")
    rho = sk[:SEED_BYTES]
    key = sk[SEED_BYTES:2 * SEED_BYTES]
    tr = sk[2 * SEED_BYTES:2 * SEED_BYTES + TR_BYTES]
    pos = 2 * SEED_BYTES + TR_BYTES
    s1 = []
    for _ in range(L):
        s1.append(_unpack_eta(sk[pos:pos + POLYETA_BYTES]))
        pos += POLYETA_BYTES
    s2 = []
    for _ in range(K):
        s2.append(_unpack_eta(sk[pos:pos + POLYETA_BYTES]))
        pos += POLYETA_BYTES
    t0 = []
    for _ in range(K):
        t0.append(_unpack_t0(sk[pos:pos + POLYT0_BYTES]))
        pos += POLYT0_BYTES
    return rho, key, tr, s1, s2, t0


# ---------------------------------------------------------------- 签名编码

def _sig_encode(ctilde: bytes, z, hint) -> bytes:
    return ctilde + b"".join(_pack_z(p) for p in z) + _pack_hints(hint)


def _sig_decode(sig: bytes):
    if len(sig) != SIG_BYTES:
        raise ValueError("签名长度错误")
    ctilde = sig[:CTILDE_BYTES]
    pos = CTILDE_BYTES
    z = []
    for _ in range(L):
        z.append(_unpack_z(sig[pos:pos + POLYZ_BYTES]))
        pos += POLYZ_BYTES
    hint = _unpack_hints(sig[pos:])
    return ctilde, z, hint


# ---------------------------------------------------------------- 主算法

def keygen(seed: bytes):
    """KeyGen_internal：32 字节种子 -> (pk, sk)。"""
    if len(seed) != SEED_BYTES:
        raise ValueError("种子必须是 32 字节")
    expanded = _shake256(seed + bytes([K, L]), 128)
    rho = expanded[:32]
    rhoprime = expanded[32:96]
    key = expanded[96:128]

    a_hat = _expand_a(rho)
    s = _expand_s(rhoprime)
    s1, s2 = s[:L], s[L:]
    s1_hat = [_ntt(p) for p in s1]

    t = []
    for i in range(K):
        acc = [0] * N
        for j in range(L):
            acc = _pointwise_add(acc, _pointwise(a_hat[i][j], s1_hat[j]))
        acc = _inv_ntt(acc)
        t.append([(acc[x] + s2[i][x]) % Q for x in range(N)])

    t1 = []
    t0 = []
    for i in range(K):
        a1 = []
        a0 = []
        for x in t[i]:
            hi, lo = _power2round(x)
            a1.append(hi)
            a0.append(lo)
        t1.append(a1)
        t0.append(a0)

    pk = _pk_encode(rho, t1)
    tr = _shake256(pk, TR_BYTES)
    sk = _sk_encode(rho, key, tr, s1, s2, t0)
    return pk, sk


def _mu(tr: bytes, msg: bytes, ctx: bytes) -> bytes:
    if len(ctx) > CTX_MAX:
        raise ValueError("context 过长")
    mprime = bytes([0, len(ctx)]) + ctx + msg
    return _shake256(tr + mprime, 64)


def sign(sk: bytes, msg: bytes, ctx: bytes = b"") -> bytes:
    """Sign_internal（确定性，rnd = 0^32）。"""
    rho, key, tr, s1, s2, t0 = _sk_decode(sk)
    a_hat = _expand_a(rho)
    mu = _mu(tr, msg, ctx)
    rho2 = _shake256(key + bytes(RND_BYTES) + mu, 64)

    s1_hat = [_ntt(p) for p in s1]
    s2_hat = [_ntt(p) for p in s2]
    t0_hat = [_ntt(p) for p in t0]

    kappa = 0
    while True:
        y = _expand_mask(rho2, kappa)
        y_hat = [_ntt(p) for p in y]

        w = []
        for i in range(K):
            acc = [0] * N
            for j in range(L):
                acc = _pointwise_add(acc, _pointwise(a_hat[i][j], y_hat[j]))
            w.append(_inv_ntt(acc))

        w1 = [[_high_bits(x) for x in poly] for poly in w]
        ctilde = _shake256(mu + _pack_w1(w1), CTILDE_BYTES)
        c = _sample_in_ball(ctilde)
        c_hat = _ntt(c)

        z = []
        ok = True
        for j in range(L):
            zz = _inv_ntt(_pointwise(c_hat, s1_hat[j]))
            poly = [_centered(y[j][x] + zz[x]) for x in range(N)]
            z.append(poly)
            if _max_abs(poly) >= GAMMA1 - BETA:
                ok = False
        if not ok:
            kappa += L
            continue

        cs2 = []
        r0_ok = True
        for i in range(K):
            prod = _inv_ntt(_pointwise(c_hat, s2_hat[i]))
            cs2.append(prod)
            diff = [(w[i][x] - prod[x]) % Q for x in range(N)]
            if max(abs(_low_bits(x)) for x in diff) >= GAMMA2 - BETA:
                r0_ok = False
        if not r0_ok:
            kappa += L
            continue

        hint = []
        weight = 0
        ct0 = []
        for i in range(K):
            prod = _inv_ntt(_pointwise(c_hat, t0_hat[i]))
            ct0.append(prod)
            if _max_abs(prod) >= GAMMA2:
                ok = False
                break
            hints = []
            for x in range(N):
                r = (w[i][x] - cs2[i][x] + prod[x]) % Q
                hints.append(_make_hint((-prod[x]) % Q, r))
            weight += sum(hints)
            hint.append(hints)
        if not ok or weight > OMEGA:
            kappa += L
            continue

        return _sig_encode(ctilde, z, hint)


def verify(pk: bytes, msg: bytes, sig: bytes, ctx: bytes = b"") -> bool:
    """Verify_internal。"""
    try:
        rho, t1 = _pk_decode(pk)
        ctilde, z, hint = _sig_decode(sig)
        if sum(sum(p) for p in hint) > OMEGA:
            return False
        if any(_max_abs(p) >= GAMMA1 - BETA for p in z):
            return False
    except (ValueError, IndexError):
        return False

    tr = _shake256(pk, TR_BYTES)
    mu = _mu(tr, msg, ctx)
    c = _sample_in_ball(ctilde)
    c_hat = _ntt(c)
    a_hat = _expand_a(rho)
    t1_hat = [_ntt([(x << D) % Q for x in poly]) for poly in t1]
    z_hat = [_ntt(p) for p in z]

    w1 = []
    for i in range(K):
        acc = [0] * N
        for j in range(L):
            acc = _pointwise_add(acc, _pointwise(a_hat[i][j], z_hat[j]))
        acc = _pointwise_sub(acc, _pointwise(c_hat, t1_hat[i]))
        w = _inv_ntt(acc)
        w1.append([_use_hint(hint[i][x], w[x]) for x in range(N)])

    ctilde2 = _shake256(mu + _pack_w1(w1), CTILDE_BYTES)
    return ctilde2 == ctilde


def _pointwise_add(a, b):
    return [(x + y) % Q for x, y in zip(a, b)]


def _pointwise_sub(a, b):
    return [(x - y) % Q for x, y in zip(a, b)]
