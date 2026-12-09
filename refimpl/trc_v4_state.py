"""TRC v4.4 状态机：DID 账户、0x09 公钥叶、转账与手续费。

对应 docs/共识算法/TRC-v4.4.md §3.7.1（叶类型）、§3.9（签名域）、§7.9（gas）。
v4.4 与 v1 的差别只在账户键与签名：键是 id32，签名是 ML-DSA-65，
首用时把公钥写进 0x09 叶，之后交易可省略公钥。
"""

import ml_dsa
import did_trc
import trc_v4 as v4
from trc_m0 import smt_root

S = 10 ** 18
CTX = b"TRC-v1"


class V4State:
    """极简状态：账户叶 + DID 公钥叶。

    accounts: id32 -> (balance, nonce, code_hash)
    keys:     id32 -> (pubkey, algo, created_at)
    """

    def __init__(self, alloc=None):
        self.accounts = {}
        self.keys = {}
        self.storage = {}                # id32 -> {slot(int): value(int)}
        for id32, balance in (alloc or {}).items():
            self.accounts[id32] = (balance, 0, v4.ZERO32)

    # ------------------------------------------------------------ 根

    def leaves(self) -> dict:
        out = {}
        for id32, (balance, nonce, code) in self.accounts.items():
            key = v4.leaf_key(v4.TAG_ACCOUNT, id32)
            out[key] = v4.leaf_hash(key, v4.acct_value(balance, nonce, code))
        for id32, (pubkey, algo, created) in self.keys.items():
            key = v4.leaf_key(v4.TAG_DID_KEY, id32)
            out[key] = v4.leaf_hash(key, v4.did_value(pubkey, created, algo))
        for id32, slots in self.storage.items():
            for slot, val in slots.items():
                slot_bytes = int(slot).to_bytes(32, "big")
                key = v4.leaf_key(v4.TAG_STORAGE, id32 + slot_bytes)
                out[key] = v4.leaf_hash(key, int(val).to_bytes(32, "big"))
        return out

    def state_root(self) -> bytes:
        return smt_root(self.leaves())

    def balance_of(self, id32: bytes) -> int:
        return self.accounts.get(id32, (0, 0, v4.ZERO32))[0]

    def nonce_of(self, id32: bytes) -> int:
        return self.accounts.get(id32, (0, 0, v4.ZERO32))[1]

    def pubkey_of(self, id32: bytes):
        item = self.keys.get(id32)
        return item[0] if item else None

    # ------------------------------------------------------------ 合约存储

    def get_storage(self, id32: bytes, slot: int) -> int:
        return self.storage.get(id32, {}).get(int(slot), 0)

    def set_storage(self, id32: bytes, slot: int, value: int):
        slot, value = int(slot), int(value)
        if value:
            self.storage.setdefault(id32, {})[slot] = value
        elif id32 in self.storage:
            self.storage[id32].pop(slot, None)

    # ------------------------------------------------------------ 交易

    def check(self, tx: dict, sig: bytes, from_pubkey: bytes = b"") -> tuple[bool, str]:
        """静态校验：版本、DID、公钥、签名、nonce、余额。不写状态。"""
        if tx.get("version", v4.VERSION) != v4.VERSION:
            return False, "bad_version"
        if tx.get("chain_id", v4.CHAIN_ID) != v4.CHAIN_ID:
            return False, "bad_chain_id"
        try:
            from_id = did_trc.parse_did(tx["from_did"])
        except (ValueError, KeyError):
            return False, "bad_from_did"
        if tx.get("to_did") == v4.SYSTEM_DID:
            return False, "system_not_supported"
        try:
            to_id = did_trc.parse_did(tx["to_did"])
        except ValueError:
            return False, "bad_to_did"
        if tx.get("data"):
            return False, "data_not_supported"

        pubkey = self.pubkey_of(from_id)
        if pubkey is None:
            if len(from_pubkey) != v4.MAX_PUBKEY_LEN:
                return False, "missing_pubkey"
            if did_trc.id32_of(from_pubkey) != from_id:
                return False, "pubkey_mismatch"
            pubkey = from_pubkey
        elif from_pubkey and from_pubkey != pubkey:
            return False, "pubkey_conflict"

        payload = v4.tx_sig_payload(tx)
        if not ml_dsa.verify(pubkey, payload, sig, CTX):
            return False, "bad_signature"

        nonce = self.nonce_of(from_id)
        if tx["nonce"] != nonce:
            return False, "bad_nonce"

        if tx["gas_limit"] < v4.GAS_TRANSFER:
            return False, "gas_limit_too_low"
        if tx["gas_price"] < v4.COEFFICIENT:
            return False, "gas_price_too_low"
        fee = v4.GAS_TRANSFER * v4.COEFFICIENT
        if self.balance_of(from_id) < tx["amount"] + fee:
            return False, "insufficient_balance"
        return True, ""

    def apply(self, tx: dict, sig: bytes, from_pubkey: bytes = b"",
              height: int = 0) -> tuple[bool, str]:
        """校验并执行一笔转账。返回 (ok, reason)。"""
        done, reason = self.check(tx, sig, from_pubkey)
        if not done:
            return False, reason
        from_id = did_trc.parse_did(tx["from_did"])
        to_id = did_trc.parse_did(tx["to_did"])

        if from_id not in self.keys:
            self.keys[from_id] = (from_pubkey, v4.ALGO_ML_DSA_65, height)

        from_bal = self.balance_of(from_id) - tx["amount"] - v4.GAS_TRANSFER * v4.COEFFICIENT
        from_nonce = self.nonce_of(from_id) + 1
        self.accounts[from_id] = (from_bal, from_nonce, v4.ZERO32)
        if to_id not in self.accounts:
            self.accounts[to_id] = (0, 0, v4.ZERO32)
        to_bal, to_nonce, to_code = self.accounts[to_id]
        self.accounts[to_id] = (to_bal + tx["amount"], to_nonce, to_code)
        return True, ""
