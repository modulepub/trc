"""TRC v4.4 规范编码（version = 2：DID + ML-DSA-65）。

对应 docs/共识算法/TRC-v4.4.md §3.2 / §3.3 / §3.7.1 / §3.8 / §3.9。
字段宽度沿用 v1 冻结表（TRC-M0-规格 §2.2）：v4.4 只把 20 字节地址换成 DID、
把 ECDSA 签名换成 ML-DSA-65，其余宽度不变。

    Header = { version u8, chain_id u32, height u64, parent_hash [32], tick u64,
               tx_root [32], state_root [32], registry_root [32], checkin_root [32],
               gas_used u64, proposer_slot u32, round u32 }

    Tx     = { version u8, chain_id u32, nonce u64,
               from_did_len u16, from_did, to_did_len u16, to_did,
               amount u128, gas_limit u64, gas_price u64, data_len u32, data }

整数一律大端定长；变长字段前置长度；排序与字段顺序不得重排。
"""

import hashlib

VERSION = 2
CHAIN_ID = 7001
SYSTEM_DID = "did:trc:system"

MAX_DID_LEN = 128
MAX_PUBKEY_LEN = 1952
MAX_SIG_LEN = 3309
ALGO_ML_DSA_65 = 1

GAS_TRANSFER = 1450
COEFFICIENT = 690_000_000_000_000
BLOCK_GAS_LIMIT = 30_000_000
MAX_BLOCK_BYTES = 2 * 1024 * 1024

ZERO32 = bytes(32)
TAG_ACCOUNT = 0x01
TAG_STORAGE = 0x02
TAG_STAKE = 0x03
TAG_SYSTEM = 0x04
TAG_REGISTRY = 0x05
TAG_CHECKIN = 0x06
TAG_BILL = 0x07
TAG_CONTRACT_NAME = 0x08
TAG_DID_KEY = 0x09


# ---------------------------------------------------------------- 基础编码

def u8(v: int) -> bytes:
    return bytes([v & 0xFF])


def u16(v: int) -> bytes:
    return int(v).to_bytes(2, "big")


def u32(v: int) -> bytes:
    return int(v).to_bytes(4, "big")


def u64(v: int) -> bytes:
    return int(v).to_bytes(8, "big")


def u128(v: int) -> bytes:
    return int(v).to_bytes(16, "big")


def var_u16(data: bytes) -> bytes:
    if len(data) > 0xFFFF:
        raise ValueError("变长字段超过 u16 上限")
    return u16(len(data)) + data


def var_u32(data: bytes) -> bytes:
    if len(data) > 0xFFFFFFFF:
        raise ValueError("变长字段超过 u32 上限")
    return u32(len(data)) + data


def _did_bytes(did: str) -> bytes:
    raw = did.encode("utf-8")
    if not raw or len(raw) > MAX_DID_LEN:
        raise ValueError(f"DID 必须是 1..{MAX_DID_LEN} 字节的 UTF-8")
    return raw


# ---------------------------------------------------------------- 交易

def canon_tx(tx: dict) -> bytes:
    data = tx.get("data", b"")
    if isinstance(data, str):
        data = bytes.fromhex(data) if data else b""
    return b"".join([
        u8(tx.get("version", VERSION)),
        u32(tx.get("chain_id", CHAIN_ID)),
        u64(tx["nonce"]),
        var_u16(_did_bytes(tx["from_did"])),
        var_u16(_did_bytes(tx["to_did"])),
        u128(tx["amount"]),
        u64(tx["gas_limit"]),
        u64(tx["gas_price"]),
        var_u32(data),
    ])


def txid(tx: dict) -> bytes:
    """txid = SHA256(canonical(Tx))，不含任何签名与首用公钥。"""
    return hashlib.sha256(canon_tx(tx)).digest()


def canon_envelope(tx: dict, sig: bytes, guardian_slot: int,
                   guardian_sig: bytes, from_pubkey: bytes = b"") -> bytes:
    """TxEnvelope 的线上编码（不进 txid）。"""
    if len(sig) != MAX_SIG_LEN or len(guardian_sig) != MAX_SIG_LEN:
        raise ValueError("ML-DSA-65 签名必须是 3309 字节")
    if len(from_pubkey) not in (0, MAX_PUBKEY_LEN):
        raise ValueError("from_pubkey 为空或 1952 字节")
    return b"".join([
        canon_tx(tx),
        sig,
        u32(guardian_slot),
        guardian_sig,
        var_u16(from_pubkey),
    ])


# ---------------------------------------------------------------- 区块头

def canon_header(hdr: dict) -> bytes:
    return b"".join([
        u8(hdr.get("version", VERSION)),
        u32(hdr.get("chain_id", CHAIN_ID)),
        u64(hdr["height"]),
        bytes(hdr["parent_hash"]),
        u64(hdr.get("tick", hdr["height"])),
        bytes(hdr["tx_root"]),
        bytes(hdr["state_root"]),
        bytes(hdr["registry_root"]),
        bytes(hdr["checkin_root"]),
        u64(hdr["gas_used"]),
        u32(hdr.get("proposer_slot", 0)),
        u32(hdr.get("round", 0)),
    ])


def block_hash(hdr: dict) -> bytes:
    return hashlib.sha256(canon_header(hdr)).digest()


def signature_digest(domain: bytes, body: bytes) -> bytes:
    """§3.9：sig_payload = SHA256("TRC:…:" || canonical(...))。"""
    return hashlib.sha256(domain + body).digest()


def tx_sig_payload(tx: dict) -> bytes:
    return signature_digest(b"TRC:TX:", canon_tx(tx))


def block_sig_payload(bh: bytes) -> bytes:
    return signature_digest(b"TRC:BLK:", bh)


def endorse_sig_payload(tid: bytes, amount: int, guardian_slot: int) -> bytes:
    return signature_digest(b"TRC:ENDR:", tid + u128(amount) + u32(guardian_slot))


def checkin_sig_payload(slot: int, tick: int) -> bytes:
    return signature_digest(b"TRC:CHK:", u32(slot) + u64(tick))


# ---------------------------------------------------------------- 状态叶

def leaf_key(tag: int, key: bytes) -> bytes:
    """叶子键 = SHA256(tag ‖ key_bytes)。"""
    return hashlib.sha256(bytes([tag]) + key).digest()


def leaf_hash(key: bytes, value: bytes) -> bytes:
    """叶哈希 = SHA256(0x00 ‖ 键 ‖ SHA256(value))。"""
    return hashlib.sha256(b"\x00" + key + hashlib.sha256(value).digest()).digest()


def acct_value(balance: int, nonce: int, code_hash: bytes = ZERO32) -> bytes:
    """0x01 账户：balance u128 ‖ nonce u64 ‖ code_hash [32]。"""
    if len(code_hash) != 32:
        raise ValueError("code_hash 必须是 32 字节")
    return u128(balance) + u64(nonce) + bytes(code_hash)


def did_value(pubkey: bytes, created_at: int = 0,
              algo: int = ALGO_ML_DSA_65) -> bytes:
    """0x09 DID 公钥：pubkey_len u16 ‖ pubkey ‖ algo u8 ‖ created_at u64。"""
    if len(pubkey) != MAX_PUBKEY_LEN:
        raise ValueError("公钥必须是 1952 字节（ML-DSA-65）")
    return u16(len(pubkey)) + pubkey + u8(algo) + u64(created_at)


def empty_root(depth: int = 256) -> bytes:
    """稀疏树空根 = EMPTY[256]，不是 32 个零。"""
    h = ZERO32
    for _ in range(depth):
        h = hashlib.sha256(b"\x01" + h + h).digest()
    return h


EMPTY_ROOT = empty_root()

STATUS_ACTIVE = 1


def registry_key(slot: int) -> bytes:
    """0x05 身份表：键 = slot u32。"""
    return leaf_key(TAG_REGISTRY, u32(slot))


def registry_value(pubkey: bytes, stake: int, status: int = STATUS_ACTIVE,
                   admitted_at: int = 0, strikes: int = 0,
                   resume_height: int = 0, probation_until: int = 0) -> bytes:
    """0x05 值：pubkey_len u16 ‖ pubkey ‖ stake u128 ‖ status u8 ‖
    admitted_at u64 ‖ strikes u16 ‖ resume_height u64 ‖ probation_until u64。"""
    if len(pubkey) != MAX_PUBKEY_LEN:
        raise ValueError("公钥必须是 1952 字节（ML-DSA-65）")
    return (u16(len(pubkey)) + pubkey + u128(stake) + u8(status) + u64(admitted_at)
            + u16(strikes) + u64(resume_height) + u64(probation_until))


def tx_root(txids) -> bytes:
    """交易树：2 的幂补零，内部节点 = SHA256(0x02 ‖ left ‖ right)，空集根全零。"""
    tids = list(txids)
    if not tids:
        return ZERO32
    size = 1
    while size < len(tids):
        size <<= 1
    layer = tids + [ZERO32] * (size - len(tids))
    while len(layer) > 1:
        layer = [hashlib.sha256(b"\x02" + layer[i] + layer[i + 1]).digest()
                 for i in range(0, len(layer), 2)]
    return layer[0]


def empty_node_hash(left: bytes, right: bytes) -> bytes:
    """内部节点 = SHA256(0x01 ‖ left ‖ right)。"""
    return hashlib.sha256(b"\x01" + left + right).digest()
