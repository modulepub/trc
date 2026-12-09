"""TRC v4.4 单节点链（version = 2：DID + ML-DSA-65）。

v4.4 是硬分叉，和 v1 的 devnode/server.py 不共用状态：
账户键是 id32、签名是 ML-DSA-65、首用携带公钥写 0x09 叶。
本文件只做「单节点 + 顺序出块」这一层，P2P、抽签、账单一律没有。
开发节点按需自动出块：mempool 非空即出块，空块不出（§3.2）。
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "refimpl"))

import did_trc
import ml_dsa
import trc_v4 as v4
from trc_v4_state import V4State
from trc_m0 import smt_root

S = 10 ** 18
CHAIN_ID = v4.CHAIN_ID
CTX = b"TRC-v1"
TOTAL_SUPPLY = 1000_000_000 * S          # 1 × 10^9 TRC
GENESIS_BALANCE = 500_000_000 * S        # 创世半量
GENESIS_STAKE = 10_000 * S
FEE = v4.GAS_TRANSFER * v4.COEFFICIENT   # 1.0005 TRC

# 创世参数（§3.10 的 params；本链是新链，不迁移任何旧状态）
PARAMS = {
    "block_gas_limit": v4.BLOCK_GAS_LIMIT,
    "registry_lag_k": 8,
    "checkin_window_w": 10,
    "min_stake": str(1000 * S),
    "crypto_suite": "ML-DSA-65",
    "did_method": "trc",
    "max_did_len": v4.MAX_DID_LEN,
    "max_pubkey_len": v4.MAX_PUBKEY_LEN,
    "max_sig_len": v4.MAX_SIG_LEN,
    "coefficient": v4.COEFFICIENT,
    "gas_transfer": v4.GAS_TRANSFER,
}


class ChainV4:
    def __init__(self, data_dir=None, auto_mine=True, seed_hex=None):
        self.data_dir = data_dir or os.environ.get("TRC_V4_DATA_DIR", HERE)
        os.makedirs(self.data_dir, exist_ok=True)
        self.key_file = os.path.join(self.data_dir, "genesis-v4-key.json")
        self.chain_file = os.path.join(self.data_dir, "chain-v4.json")
        self.genesis_file = os.path.join(self.data_dir, "genesis-v4.json")
        self.auto_mine = auto_mine
        self.mempool = []
        self.blocks = []
        self.validators = []
        self.params = dict(PARAMS)
        self.genesis_alloc = {}

        seed = self._load_or_create_seed(seed_hex)
        self.pk, self.sk = ml_dsa.keygen(seed)
        self.id32 = did_trc.id32_of(self.pk)
        self.did = did_trc.did_of(self.pk)
        self.state = V4State()
        if not self._load():
            self._genesis()
        self._load_genesis_doc()

    # ------------------------------------------------------------ 密钥与持久化

    def _load_or_create_seed(self, seed_hex=None):
        if seed_hex:
            return bytes.fromhex(seed_hex)
        if os.path.exists(self.key_file):
            try:
                d = json.load(open(self.key_file, encoding="utf-8"))
                seed = bytes.fromhex(d["seed"])
                if len(seed) == 32:
                    return seed
            except Exception:
                pass
        seed = os.urandom(32)
        tmp = self.key_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"note": "TRC v4.4 devnode 验证者种子；只在本机，绝不提交",
                       "seed": seed.hex()}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.key_file)
        return seed

    def save(self):
        d = {
            "chain_id": CHAIN_ID,
            "blocks": self.blocks,
            "validators": self.validators,
            "accounts": {k.hex(): [b, n, c.hex()] for k, (b, n, c) in self.state.accounts.items()},
            "keys": {k.hex(): [pk.hex(), algo, created]
                     for k, (pk, algo, created) in self.state.keys.items()},
        }
        tmp = self.chain_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, self.chain_file)

    def _load(self):
        if not os.path.exists(self.chain_file):
            return False
        try:
            d = json.load(open(self.chain_file, encoding="utf-8"))
            self.blocks = d["blocks"]
            self.validators = d.get("validators", [])
            self.state = V4State()
            for k, (b, n, c) in d["accounts"].items():
                self.state.accounts[bytes.fromhex(k)] = (b, n, bytes.fromhex(c))
            for k, (pk, algo, created) in d["keys"].items():
                self.state.keys[bytes.fromhex(k)] = (bytes.fromhex(pk), algo, created)
            return len(self.blocks) > 0
        except Exception:
            self.blocks = []
            self.validators = []
            self.state = V4State()
            return False

    # ------------------------------------------------------------ 创世

    def _genesis(self):
        self.state.accounts[self.id32] = (GENESIS_BALANCE, 0, v4.ZERO32)
        self.state.keys[self.id32] = (self.pk, v4.ALGO_ML_DSA_65, 0)
        self.genesis_alloc = {self.did: str(GENESIS_BALANCE)}
        self.validators = [{"slot": 0, "pubkey": self.pk.hex(),
                            "stake": GENESIS_STAKE, "status": "active"}]
        header = {"version": v4.VERSION, "chain_id": CHAIN_ID, "height": 0,
                  "parent_hash": v4.ZERO32.hex(), "tick": 0,
                  "tx_root": v4.ZERO32.hex(),
                  "state_root": self.state.state_root().hex(),
                  "registry_root": self.registry_root().hex(),
                  "checkin_root": v4.EMPTY_ROOT.hex(),
                  "gas_used": 0, "proposer_slot": 0, "round": 0}
        bh = self._block_hash(header)
        self.blocks = [{"header": header, "hash": bh.hex(),
                        "sig": self._sign(v4.block_sig_payload(bh)).hex(),
                        "txs": [], "seen_at": self._now()}]
        self.save()

    # ------------------------------------------------------------ 创世表

    def _load_genesis_doc(self):
        if os.path.exists(self.genesis_file):
            try:
                d = json.load(open(self.genesis_file, encoding="utf-8"))
                if isinstance(d.get("params"), dict):
                    self.params = d["params"]
                if isinstance(d.get("alloc"), dict):
                    self.genesis_alloc = d["alloc"]
                if d.get("genesis_hash"):
                    return
            except Exception:
                pass
        self._write_genesis_doc()

    def _write_genesis_doc(self):
        doc = {
            "chain_id": CHAIN_ID,
            "version": v4.VERSION,
            "alloc": dict(sorted(self.genesis_alloc.items())),
            "validators": [self._validator_view(v) for v in self.validators],
            "params": self.params,
            "genesis_hash": self.blocks[0]["hash"] if self.blocks else "",
        }
        tmp = self.genesis_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, self.genesis_file)

    @staticmethod
    def _validator_view(val):
        pk = bytes.fromhex(val["pubkey"])
        return {"slot": val["slot"], "did": did_trc.did_of(pk),
                "pubkey": val["pubkey"], "stake": str(val["stake"]),
                "status": val["status"]}

    def params_info(self) -> dict:
        return {"chain_id": CHAIN_ID, "version": v4.VERSION,
                "genesis_hash": self.blocks[0]["hash"],
                "params": self.params,
                "validators": [self._validator_view(v) for v in self.validators]}

    def validators_info(self) -> dict:
        return {"registry_root": self.head["header"]["registry_root"],
                "validators": [self._validator_view(v) for v in self.validators]}

    def check_sig(self, pubkey_hex: str, digest_hex: str, sig_hex: str,
                  ctx="TRC-v1") -> dict:
        try:
            pk = bytes.fromhex(pubkey_hex)
            digest = bytes.fromhex(digest_hex)
            sig = bytes.fromhex(sig_hex)
        except ValueError:
            return {"error": "bad_hex"}
        if len(pk) != v4.MAX_PUBKEY_LEN:
            return {"error": "bad_pubkey_len"}
        if len(digest) != 32:
            return {"error": "bad_digest_len"}
        c = ctx.encode("utf-8") if isinstance(ctx, str) else ctx
        return {"ok": ml_dsa.verify(pk, digest, sig, c)}

    # ------------------------------------------------------------ 根与编码

    @staticmethod
    def _now():
        return int(time.time() * 1000)

    def _sign(self, digest: bytes) -> bytes:
        return ml_dsa.sign(self.sk, digest, CTX)

    @staticmethod
    def _header_bytes(header: dict) -> dict:
        out = dict(header)
        for f in ("parent_hash", "tx_root", "state_root", "registry_root", "checkin_root"):
            out[f] = bytes.fromhex(header[f])
        return out

    def _block_hash(self, header: dict) -> bytes:
        return v4.block_hash(self._header_bytes(header))

    def registry_root(self) -> bytes:
        leaves = {}
        for val in self.validators:
            key = v4.registry_key(val["slot"])
            value = v4.registry_value(bytes.fromhex(val["pubkey"]), val["stake"],
                                      v4.STATUS_ACTIVE if val["status"] == "active" else 0,
                                      val.get("admitted_at", 0))
            leaves[key] = v4.leaf_hash(key, value)
        return smt_root(leaves)

    def state_root(self) -> bytes:
        return self.state.state_root()

    # ------------------------------------------------------------ 查询

    @property
    def head(self):
        return self.blocks[-1]

    @property
    def height(self) -> int:
        return self.head["header"]["height"]

    def status(self) -> dict:
        return {
            "chain_id": CHAIN_ID, "version": v4.VERSION,
            "height": self.height, "hash": self.head["hash"],
            "state_root": self.head["header"]["state_root"],
            "registry_root": self.head["header"]["registry_root"],
            "genesis": self.blocks[0]["hash"],
            "validator_did": self.did, "validator_pubkey": self.pk.hex(),
            "stake": GENESIS_STAKE, "supply": TOTAL_SUPPLY,
            "coefficient": v4.COEFFICIENT, "gas_transfer": v4.GAS_TRANSFER,
            "fee_transfer": str(FEE), "mempool": len(self.mempool),
            "blocks": len(self.blocks), "accounts": len(self.state.accounts),
            "dids": len(self.state.keys), "now": self._now(),
        }

    def account(self, q: str) -> dict:
        if q.startswith("did:trc:"):
            try:
                id32 = did_trc.parse_did(q)
            except ValueError:
                return {"error": "invalidDid"}
            did = q
        else:
            try:
                id32 = bytes.fromhex(q.removeprefix("0x"))
            except ValueError:
                return {"error": "bad address"}
            did = did_trc.did_from_id32(id32)
        if len(id32) != 32:
            return {"error": "bad address"}
        bal, nonce, code = self.state.accounts.get(id32, (0, 0, v4.ZERO32))
        pub = self.state.keys.get(id32)
        history = []
        for b in reversed(self.blocks):
            for env in b["txs"]:
                tx = env["tx"]
                if tx["from_did"] == did or tx["to_did"] == did:
                    history.append({
                        "txid": env["txid"], "from": tx["from_did"],
                        "to": tx["to_did"], "amount": str(tx["amount"]),
                        "status": env.get("status", "success"),
                        "height": b["header"]["height"], "seen_at": b["seen_at"],
                        "direction": "out" if tx["from_did"] == did else "in",
                    })
        return {"did": did, "id32": id32.hex(), "balance": str(bal),
                "nonce": nonce, "code_hash": code.hex(),
                "pubkey": pub[0].hex() if pub else "",
                "created_at": pub[2] if pub else None,
                "history": history[:50]}

    def resolve_did(self, did: str):
        try:
            id32 = did_trc.parse_did(did)
        except ValueError:
            return None
        item = self.state.keys.get(id32)
        if not item:
            return None
        return item

    def did_document(self, did: str):
        item = self.resolve_did(did)
        if item is None:
            return did_trc.resolution_result(None)
        pk, _algo, created = item
        res = did_trc.resolution_result(pk, height=created)
        res["didDocumentMetadata"]["created"] = self._height_time(created)
        res["didDocumentMetadata"]["updated"] = self._height_time(created)
        return res

    def _height_time(self, height: int) -> str:
        for b in self.blocks:
            if b["header"]["height"] == height:
                ts = b["seen_at"] // 1000
                return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
        return "1970-01-01T00:00:00Z"

    def blocks_list(self, limit=50, offset=0) -> list:
        rows = [{"height": b["header"]["height"], "hash": b["hash"],
                 "parent": b["header"]["parent_hash"],
                 "state_root": b["header"]["state_root"],
                 "txs": len(b["txs"]), "gas_used": b["header"]["gas_used"],
                 "seen_at": b["seen_at"]} for b in reversed(self.blocks)]
        return rows[offset:offset + limit]

    def find_block(self, q: str):
        for b in self.blocks:
            if b["hash"] == q or str(b["header"]["height"]) == str(q):
                return b
        return None

    def find_tx(self, txid_hex: str):
        for b in self.blocks:
            for env in b["txs"]:
                if env["txid"] == txid_hex:
                    return {"tx": env["tx"], "sig": env["sig"],
                            "guardian_slot": env["guardian_slot"],
                            "guardian_sig": env["guardian_sig"],
                            "from_pubkey": env.get("from_pubkey", ""),
                            "status": env.get("status", "success"),
                            "height": b["header"]["height"], "block_hash": b["hash"]}
        return None

    def txs_list(self, limit=50, offset=0) -> list:
        out = []
        for b in reversed(self.blocks):
            for env in b["txs"]:
                out.append({"txid": env["txid"], "from": env["tx"]["from_did"],
                            "to": env["tx"]["to_did"], "amount": str(env["tx"]["amount"]),
                            "status": env.get("status", "success"),
                            "height": b["header"]["height"],
                            "seen_at": b["seen_at"]})
        return out[offset:offset + limit]

    # ------------------------------------------------------------ 交易

    @staticmethod
    def _normalize_tx(tx: dict) -> dict:
        out = dict(tx)
        out.setdefault("version", v4.VERSION)
        out.setdefault("chain_id", CHAIN_ID)
        data = out.get("data", "")
        if isinstance(data, (bytes, bytearray)):
            data = bytes(data).hex()
        out["data"] = data or ""
        for f in ("nonce", "amount", "gas_limit", "gas_price"):
            out[f] = int(out[f])
        return out

    def prepare(self, from_did: str, to_did: str, amount: int) -> dict:
        try:
            from_id = did_trc.parse_did(from_did)
        except ValueError:
            return {"error": "invalidDid"}
        tx = {"version": v4.VERSION, "chain_id": CHAIN_ID,
              "nonce": self.state.nonce_of(from_id),
              "from_did": from_did, "to_did": to_did,
              "amount": int(amount), "gas_limit": v4.GAS_TRANSFER,
              "gas_price": v4.COEFFICIENT, "data": ""}
        return {"tx": tx, "digest": v4.tx_sig_payload(self._normalize_tx(tx)).hex(),
                "fee": str(FEE)}

    def submit(self, tx: dict, sig_hex: str, from_pubkey_hex: str = "") -> dict:
        tx = self._normalize_tx(tx)
        try:
            sig = bytes.fromhex(sig_hex)
            pub = bytes.fromhex(from_pubkey_hex) if from_pubkey_hex else b""
        except ValueError:
            return {"error": "bad_hex"}

        ok, why = self.state.check(tx, sig, pub)
        if not ok:
            return {"ok": False, "error": why}

        # 同一账户已有待打包交易时，要求 nonce 接续
        pending = sum(1 for e in self.mempool if e["tx"]["from_did"] == tx["from_did"])
        expect = self.state.nonce_of(did_trc.parse_did(tx["from_did"])) + pending
        if tx["nonce"] != expect:
            return {"ok": False, "error": "bad_nonce_pending"}

        tid = v4.txid(tx)
        env = {"tx": tx, "sig": sig.hex(), "guardian_slot": 0,
               "guardian_sig": self._sign(
                   v4.endorse_sig_payload(tid, tx["amount"], 0)).hex(),
               "from_pubkey": pub.hex(), "txid": tid.hex(), "status": "pending"}
        self.mempool.append(env)
        out = {"ok": True, "txid": tid.hex(), "pending": True}
        if self.auto_mine:
            block = self.mine()
            out["block"] = block
            out["pending"] = False
        return out

    def mine(self):
        if not self.mempool:
            return {"error": "mempool empty"}
        height = self.height + 1
        accepted, rejected = [], []
        for env in sorted(self.mempool, key=lambda e: (e["tx"]["from_did"], e["tx"]["nonce"])):
            tx = env["tx"]
            pub = bytes.fromhex(env["from_pubkey"]) if env["from_pubkey"] else b""
            ok, why = self.state.apply(tx, bytes.fromhex(env["sig"]), pub, height)
            if ok:
                env["status"] = "success"
                accepted.append(env)
            else:
                env["status"] = "failed"
                env["error"] = why
                rejected.append(env)

        fee = FEE * len(accepted)
        bal, nonce, code = self.state.accounts.get(self.id32, (0, 0, v4.ZERO32))
        self.state.accounts[self.id32] = (bal + fee, nonce, code)

        header = {"version": v4.VERSION, "chain_id": CHAIN_ID, "height": height,
                  "parent_hash": self.head["hash"], "tick": height,
                  "tx_root": v4.tx_root([bytes.fromhex(e["txid"]) for e in accepted]).hex(),
                  "state_root": self.state.state_root().hex(),
                  "registry_root": self.registry_root().hex(),
                  "checkin_root": v4.EMPTY_ROOT.hex(),
                  "gas_used": v4.GAS_TRANSFER * len(accepted),
                  "proposer_slot": 0, "round": 0}
        bh = self._block_hash(header)
        block = {"header": header, "hash": bh.hex(),
                 "sig": self._sign(v4.block_sig_payload(bh)).hex(),
                 "txs": accepted + rejected, "seen_at": self._now()}
        self.blocks.append(block)
        self.mempool = []
        self.save()
        return {"height": height, "hash": bh.hex(), "txs": len(accepted),
                "failed": len(rejected), "gas_used": header["gas_used"]}
