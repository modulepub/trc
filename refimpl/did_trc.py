"""did:trc 方法（草案 0.1）的参考实现。

对应文档：docs/共识算法/did-trc-method.md 与 TRC-v4.4.md §3.9。

    id32 = SHA-256("TRC:DID:" || pubkey)          // 32 字节账户键
    did  = "did:trc:" + multibase-base58btc(0x12 0x20 || id32)

DID 只是 id32 的外部表示；链上只存公钥（0x09 叶），DID 可随时重算。
"""

import base64
import hashlib

DID_PREFIX = "did:trc:"
DID_METHOD = "trc"
SYSTEM_DID = "did:trc:system"
ID_BYTES = 32
PUBKEY_BYTES = 1952                     # ML-DSA-65
DID_LEN = len(DID_PREFIX) + 1 + 46      # 'z' + base58(34 字节 multihash) = 46 字符

MULTIHASH_SHA2_256 = bytes([0x12, 0x20])
B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_INDEX = {c: i for i, c in enumerate(B58_ALPHABET)}


def b58encode(data: bytes) -> str:
    n = int.from_bytes(data, "big")
    out = []
    while n > 0:
        n, r = divmod(n, 58)
        out.append(B58_ALPHABET[r])
    pad = 0
    for b in data:
        if b != 0:
            break
        pad += 1
    return "1" * pad + "".join(reversed(out))


def b58decode(text: str) -> bytes:
    n = 0
    for ch in text:
        if ch not in _B58_INDEX:
            raise ValueError("非 base58btc 字符")
        n = n * 58 + _B58_INDEX[ch]
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = 0
    for ch in text:
        if ch != "1":
            break
        pad += 1
    return b"\x00" * pad + body


def id32_of(pubkey: bytes) -> bytes:
    """账户键：SHA-256("TRC:DID:" || pubkey)。"""
    if len(pubkey) != PUBKEY_BYTES:
        raise ValueError(f"公钥必须是 {PUBKEY_BYTES} 字节（ML-DSA-65）")
    return hashlib.sha256(b"TRC:DID:" + pubkey).digest()


def did_of(pubkey: bytes) -> str:
    """由公钥导出 did:trc:z… —— 与 TRC-v4.4 §3.9 示例逐字节一致。"""
    return did_from_id32(id32_of(pubkey))


def did_from_id32(id32: bytes) -> str:
    if len(id32) != ID_BYTES:
        raise ValueError("id32 必须是 32 字节")
    return DID_PREFIX + "z" + b58encode(MULTIHASH_SHA2_256 + id32)


def is_valid_did(text: str) -> bool:
    try:
        parse_did(text)
        return True
    except ValueError:
        return False


def parse_did(text: str) -> bytes:
    """DID -> id32。非法 DID 抛 ValueError（对应解析错误 invalidDid）。"""
    if text == SYSTEM_DID:
        raise ValueError("did:trc:system 不对应任何公钥")
    if not text.startswith(DID_PREFIX):
        raise ValueError("不是 did:trc（invalidDid）")
    body = text[len(DID_PREFIX):]
    if len(body) != 1 + 46 or body[0] != "z":
        raise ValueError("DID 长度或 multibase 前缀不对（invalidDid）")
    raw = b58decode(body[1:])
    if len(raw) != 34 or raw[:2] != MULTIHASH_SHA2_256:
        raise ValueError("multihash 前缀不对（invalidDid）")
    return raw[2:]


def did_document(pubkey: bytes) -> dict:
    """§3.9 示例 2 的 didDocument 结构。"""
    did = did_of(pubkey)
    vm_id = f"{did}#ml-dsa-65"
    pub = base64.urlsafe_b64encode(pubkey).decode().rstrip("=")
    return {
        "@context": ["https://www.w3.org/ns/did/v1"],
        "id": did,
        "verificationMethod": [{
            "id": vm_id,
            "type": "JsonWebKey2020",
            "controller": did,
            "publicKeyJwk": {"kty": "AKP", "alg": "ML-DSA-65", "pub": pub},
        }],
        "authentication": [vm_id],
        "assertionMethod": [vm_id],
    }


def resolution_result(pubkey: bytes | None, height: int | None = None) -> dict:
    """GET /did/{did} 的响应体（did-trc-method.md §3）。"""
    if pubkey is None:
        return {"didDocument": None,
                "didResolutionMetadata": {"error": "notFound"},
                "didDocumentMetadata": {}}
    meta = {"contentType": "application/did+ld+json"}
    doc_meta = {
        "created": "1970-01-01T00:00:00Z",
        "updated": "1970-01-01T00:00:00Z",
        "versionId": "1",
        "deactivated": False,
    }
    if height is not None:
        doc_meta["trc:height"] = height
    return {"didDocument": did_document(pubkey),
            "didResolutionMetadata": meta,
            "didDocumentMetadata": doc_meta}
