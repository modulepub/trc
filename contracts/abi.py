"""最小 ABI 编解码：够部署与测试 GC 合约用。

支持 uint256 / address / bool / bytes32 / string / string[] / uint256[]。
"""


def _ceil32(n):
    return (n + 31) // 32 * 32


def word(n):
    return int(n).to_bytes(32, "big")


def _enc_static(t, v):
    if t.startswith("uint"):
        return word(v)
    if t == "address":
        if isinstance(v, str):
            v = v.lower().replace("0x", "")
            v = bytes.fromhex(v)
        return bytes(v).rjust(32, b"\0")
    if t == "bool":
        return word(1 if v else 0)
    if t == "bytes32":
        b = v if isinstance(v, (bytes, bytearray)) else bytes.fromhex(str(v).replace("0x", ""))
        return bytes(b).rjust(32, b"\0")
    raise ValueError("static type " + t)


def _is_dynamic(t):
    return t == "string" or t.endswith("[]")


def _enc_dynamic(t, v):
    if t == "string":
        b = v.encode("utf-8") if isinstance(v, str) else bytes(v)
        return word(len(b)) + b + b"\0" * (_ceil32(len(b)) - len(b))
    if t == "string[]":
        n = len(v)
        elems = [_enc_dynamic("string", s) for s in v]
        base = 32 * n
        offs, cur = [], base
        for e in elems:
            offs.append(cur)
            cur += len(e)
        return word(n) + b"".join(word(o) for o in offs) + b"".join(elems)
    if t == "uint256[]":
        return word(len(v)) + b"".join(word(x) for x in v)
    raise ValueError("dynamic type " + t)


def encode(types, values):
    heads, tails, dyn = [], [], []
    for t, v in zip(types, values):
        if _is_dynamic(t):
            heads.append(None)
            tails.append(_enc_dynamic(t, v))
            dyn.append(True)
        else:
            heads.append(_enc_static(t, v))
            tails.append(b"")
            dyn.append(False)
    base = 32 * len(types)
    out, cur = [], base
    for i in range(len(types)):
        if dyn[i]:
            out.append(word(cur))
            cur += len(tails[i])
        else:
            out.append(heads[i])
    return b"".join(out) + b"".join(tails[i] for i in range(len(types)) if dyn[i])


def selector(sig):
    from trc_keccak import keccak256

    return keccak256(sig.encode("utf-8"))[:4]


def call_data(sig, types=(), values=()):
    return selector(sig) + encode(list(types), list(values))


def decode(types, data):
    """按静态/动态混合解码返回值；offset 一律相对 data 起点。"""
    out = []
    for i, t in enumerate(types):
        pos = i * 32
        if t == "string":
            off = int.from_bytes(data[pos:pos + 32], "big")
            n = int.from_bytes(data[off:off + 32], "big")
            out.append(data[off + 32:off + 32 + n].decode("utf-8", "replace"))
        elif t == "string[]":
            off = int.from_bytes(data[pos:pos + 32], "big")
            n = int.from_bytes(data[off:off + 32], "big")
            base = off + 32
            items = []
            for k in range(n):
                eo = int.from_bytes(data[base + 32 * k:base + 32 * k + 32], "big")
                p = base + eo
                ln = int.from_bytes(data[p:p + 32], "big")
                items.append(data[p + 32:p + 32 + ln].decode("utf-8", "replace"))
            out.append(items)
        elif t == "uint256[]":
            off = int.from_bytes(data[pos:pos + 32], "big")
            n = int.from_bytes(data[off:off + 32], "big")
            out.append([int.from_bytes(data[off + 32 + 32 * k:off + 64 + 32 * k], "big")
                        for k in range(n)])
        else:
            raw = data[pos:pos + 32]
            if t == "address":
                out.append("0x" + raw[12:].hex())
            elif t == "bool":
                out.append(bool(int.from_bytes(raw, "big")))
            elif t == "bytes32":
                out.append("0x" + raw.hex())
            else:
                out.append(int.from_bytes(raw, "big"))
    return out


def decode_one(t, data):
    return decode([t], data)[0]
