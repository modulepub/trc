"""secp256k1 签名与地址派生（与白皮书 §3.9 同一套字节规则）。

节点、部署脚本、测试共用一份：地址 = keccak256(未压缩公钥)[-20:]，
钱包签名是 personal_sign，即 keccak('\\x19Ethereum Signed Message:\\n32' ‖ digest)。
"""
import os

from trc_keccak import keccak256

P = 2 ** 256 - 2 ** 32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    if p[0] == q[0] and (p[1] + q[1]) % P == 0:
        return None
    if p == q:
        l = 3 * p[0] * p[0] * pow(2 * p[1], P - 2, P) % P
    else:
        l = (q[1] - p[1]) * pow(q[0] - p[0], P - 2, P) % P
    x = (l * l - p[0] - q[0]) % P
    return (x, (l * (p[0] - x) - p[1]) % P)


def _mul(k, p):
    r = None
    while k:
        if k & 1:
            r = _add(r, p)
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
        if k == 0:
            continue
        R = _mul(k, (GX, GY))
        r = R[0] % N
        if r == 0:
            continue
        s = (pow(k, N - 2, N) * (z + r * priv)) % N
        if s == 0:
            continue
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
    if x >= P:
        return None
    y2 = (pow(x, 3, P) + 7) % P
    y = pow(y2, (P + 1) // 4, P)
    if (y * y) % P != y2:
        return None
    if (y & 1) != (recid & 1):
        y = P - y
    R = (x, y)
    z = int.from_bytes(digest, "big") % N
    rinv = pow(r, N - 2, N)
    q = _add(_mul(s * rinv % N, R), _mul((-z * rinv) % N, (GX, GY)))
    return bytes([2 + (q[1] & 1)]) + q[0].to_bytes(32, "big")


def uncompress(pub33: bytes) -> bytes:
    x = int.from_bytes(pub33[1:], "big")
    y = pow((x * x * x + 7) % P, (P + 1) // 4, P)
    if (y & 1) != (pub33[0] & 1):
        y = P - y
    return x.to_bytes(32, "big") + y.to_bytes(32, "big")


def addr_of(pub33: bytes) -> bytes:
    return keccak256(uncompress(pub33))[12:]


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


def verify_wallet(digest32: bytes, sig65: bytes):
    """钱包的 personal_sign。"""
    wrapped = keccak256(b"\x19Ethereum Signed Message:\n32" + digest32)
    return recover_sig(wrapped, sig65)


def new_key():
    """随机私钥（32 字节）与地址。本地测试用。"""
    while True:
        priv = int.from_bytes(os.urandom(32), "big") % N
        if priv:
            break
    pub = pub_compressed(priv)
    return priv.to_bytes(32, "big"), addr_of(pub), pub


def personal_sign(priv: bytes, digest32: bytes) -> bytes:
    """钱包口径：签 keccak('\\x19Ethereum Signed Message:\\n32' ‖ digest)，并给出 v=27/28。"""
    wrapped = keccak256(b"\x19Ethereum Signed Message:\n32" + digest32)
    sig = sign(int.from_bytes(priv, "big"), wrapped)
    return sig[:64] + bytes([sig[64] + 27 if sig[64] < 2 else sig[64]])
