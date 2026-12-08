"""keccak256（EVM 地址派生与 EIP-191 验签共用）。

纯 Python 实现，够本地与参考实现用；与白皮书 §3.9 的地址派生同一套字节规则。
"""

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
