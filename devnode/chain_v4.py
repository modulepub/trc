"""TRC v4.4 单节点链（version = 2：DID + ML-DSA-65）。

v4.4 是硬分叉，和 v1 的 devnode/server.py 不共用状态：
账户键是 id32、签名是 ML-DSA-65、首用携带公钥写 0x09 叶。
本文件只做「单节点 + 顺序出块」这一层，P2P、抽签、账单一律没有。
开发节点按需自动出块：mempool 非空即出块，空块不出（§3.2）。
"""

import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "refimpl"))
sys.path.insert(0, HERE)

ARTIFACT_DIR = os.path.join(ROOT, "contracts", "build")
SOURCE_DIR = os.path.join(ROOT, "contracts", "src")
DEPLOYMENTS_V4 = os.path.join(ARTIFACT_DIR, "deployments-v4.json")

import did_trc
import ml_dsa
import trc_keccak
import trc_v4 as v4
from evm import EVM, Host
from trc_v4_state import V4State
from trc_m0 import smt_root

S = 10 ** 18
CHAIN_ID = v4.CHAIN_ID
CTX = b"TRC-v1"
TOTAL_SUPPLY = 1000_000_000 * S          # 1 × 10^9 TRC
GENESIS_BALANCE = 500_000_000 * S        # 创世半量
GENESIS_STAKE = 10_000 * S
FEE = v4.GAS_TRANSFER * v4.COEFFICIENT   # 一次转账的手续费

# 合约层（§4.11 / §7.9.3）
DEPLOY_BASE = 64_000                     # 部署基础 gas（1 KB 代码约 64,000）
CALL_BASE = 21_000                       # 调用基础 gas
MAX_CODE = 24_576                        # 合约代码上限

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


def _strip_cbor_metadata(code: bytes) -> bytes:
    """去掉 Solidity runtime 尾部的 CBOR metadata，避免编译器 metadata 哈希影响核对。"""
    if len(code) < 4:
        return code
    n = int.from_bytes(code[-2:], "big")
    if 0 < n <= 256 and n + 2 <= len(code):
        return code[:-(n + 2)]
    return code


def _normalized_runtime(code: bytes, refs: dict) -> bytes:
    """把构造期 immutable 槽位置零；这些槽位在部署时才会被写入。"""
    out = bytearray(code)
    for entries in (refs or {}).values():
        for item in entries:
            start = int(item.get("start", 0))
            length = int(item.get("length", 0))
            if length > 0 and 0 <= start <= len(out) - length:
                out[start:start + length] = b"\0" * length
    return _strip_cbor_metadata(bytes(out))


class ContractArtifacts:
    """本地 build 产物的根名字目录，用于核对链上 runtime 的真实来源。

    名称不是前端编出来的：只有 runtime（忽略 immutable 槽位与 metadata）与
    build 产物逐字节一致，或 DID 在 deployments-v4.json 中有部署记录，才算根合约。
    """

    def __init__(self, artifact_dir=ARTIFACT_DIR, deployments_file=DEPLOYMENTS_V4):
        self.by_size = {}
        self.by_name = {}
        self.deployment_names = {}
        self.available = os.path.isdir(artifact_dir)
        if not self.available:
            return
        for filename in sorted(os.listdir(artifact_dir)):
            if not filename.endswith(".json") or filename.startswith("deployments"):
                continue
            path = os.path.join(artifact_dir, filename)
            try:
                art = json.load(open(path, encoding="utf-8"))
                runtime = bytes.fromhex(str(art["deployed"]).removeprefix("0x"))
                refs = art.get("immutableReferences") or {}
                entry = {
                    "name": str(art.get("contractName") or ""),
                    "source": str(art.get("source") or ""),
                    "abi": art.get("abi") or [],
                    "bytecode": str(art.get("bytecode") or ""),
                    "deployed": runtime.hex(),
                    "runtime_size": len(runtime),
                    "refs": refs,
                    "normalized": _normalized_runtime(runtime, refs),
                    "path": path,
                }
            except Exception:
                continue
            if not entry["name"]:
                continue
            self.by_name[entry["name"]] = entry
            self.by_size.setdefault(entry["runtime_size"], []).append(entry)
        try:
            records = json.load(open(deployments_file, encoding="utf-8"))
            for key, value in records.items():
                if key.endswith("Alias") or key in ("deployer", "deployer_alias"):
                    continue
                if isinstance(value, str) and value.startswith("did:trc:"):
                    self.deployment_names[value] = key
        except Exception:
            pass

    def match(self, code: bytes):
        candidates = self.by_size.get(len(code), [])
        for entry in candidates:
            if _normalized_runtime(code, entry["refs"]) == entry["normalized"]:
                return entry
        return None

    def source_text(self, source: str):
        if not source:
            return None
        path = os.path.normpath(os.path.join(SOURCE_DIR, source))
        if not path.startswith(os.path.normpath(SOURCE_DIR) + os.sep):
            return None
        try:
            return open(path, "r", encoding="utf-8").read()
        except OSError:
            return None


_ARTIFACTS = None


def get_contract_artifacts():
    global _ARTIFACTS
    if _ARTIFACTS is None:
        _ARTIFACTS = ContractArtifacts()
    return _ARTIFACTS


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
        self.contracts = {}
        self.contract_artifacts = get_contract_artifacts()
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
            "contracts": self.contracts,
            "storage": {k.hex(): {str(s): int(val) for s, val in slots.items()}
                        for k, slots in self.state.storage.items()},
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
            self.contracts = d.get("contracts", {})
            self.state = V4State()
            for k, (b, n, c) in d["accounts"].items():
                self.state.accounts[bytes.fromhex(k)] = (b, n, bytes.fromhex(c))
            for k, slots in d.get("storage", {}).items():
                id32 = bytes.fromhex(k)
                self.state.storage[id32] = {int(s): int(val) for s, val in slots.items()}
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
            "dids": len(self.state.keys), "contracts": len(self.contracts),
            "now": self._now(),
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
                            "gas_used": env.get("gas_used", 0),
                            "fee": str(env.get("fee", 0)),
                            "output": env.get("output", ""),
                            "error": env.get("error", ""),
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

    # ------------------------------------------------------------ 合约

    @staticmethod
    def evm_alias(did: str) -> bytes:
        """EVM 侧 20 字节别名（§4.11）：SHA-256("TRC:EVM:" ‖ did) 的后 20 字节。"""
        return hashlib.sha256(b"TRC:EVM:" + did.encode("utf-8")).digest()[-20:]

    @staticmethod
    def contract_id32(deployer_id32: bytes, nonce: int) -> bytes:
        return hashlib.sha256(b"TRC:CONTRACT:" + deployer_id32
                              + int(nonce).to_bytes(8, "big")).digest()

    def contract_did_of(self, deployer_did: str, nonce: int) -> str:
        return did_trc.did_from_id32(
            self.contract_id32(did_trc.parse_did(deployer_did), nonce))

    def _contract_meta(self, id32: bytes, rec: dict) -> dict:
        """根名字只来自三处：手动登记、部署记录、build 产物逐字节核对。"""
        did = did_trc.did_from_id32(id32)
        code = bytes.fromhex(rec["code"])
        art = self.contract_artifacts.match(code)
        recorded = self.contract_artifacts.deployment_names.get(did)
        name = str(rec.get("name") or recorded or (art["name"] if art else ""))
        verified = bool(name)
        if verified:
            if rec.get("name"):
                source_kind = "registered"
            elif recorded:
                source_kind = "deployment"
            else:
                source_kind = "artifact"
        else:
            source_kind = "unverified"
        return {
            "name": name,
            "root_name": name,
            "verified": verified,
            "verified_by": source_kind,
            "source": (art or {}).get("source", ""),
            "artifact": (art or {}).get("name", ""),
            "abi": (art or {}).get("abi", []),
        }

    def contract_info(self, q: str) -> dict:
        try:
            id32 = did_trc.parse_did(q) if q.startswith("did:trc:") else bytes.fromhex(q)
        except ValueError:
            return {"error": "invalidDid"}
        rec = self.contracts.get(id32.hex())
        if rec is None:
            return {"error": "contract not found"}
        code = bytes.fromhex(rec["code"])
        bal, nonce, code_hash = self.state.accounts.get(id32, (0, 0, v4.ZERO32))
        slots = {f"0x{s:064x}": f"0x{v:064x}"
                 for s, v in sorted(self.state.storage.get(id32, {}).items()) if v}
        meta = self._contract_meta(id32, rec)
        return {"did": did_trc.did_from_id32(id32), "id32": id32.hex(),
                "deployer": rec.get("deployer", ""), "created": rec.get("created", 0),
                "code_size": len(code), "code": rec["code"],
                "code_hash": code_hash.hex(), "balance": str(bal),
                "nonce": nonce, "storage": slots,
                "name": meta["name"], "root_name": meta["root_name"],
                "verified": meta["verified"], "verified_by": meta["verified_by"],
                "source": meta["source"], "artifact": meta["artifact"]}

    def contracts_list(self) -> list:
        out = []
        for id32hex, rec in self.contracts.items():
            id32 = bytes.fromhex(id32hex)
            bal, _n, code_hash = self.state.accounts.get(id32, (0, 0, v4.ZERO32))
            meta = self._contract_meta(id32, rec)
            out.append({"did": did_trc.did_from_id32(id32),
                        "deployer": rec.get("deployer", ""),
                        "created": rec.get("created", 0),
                        "code_size": len(rec["code"]) // 2,
                        "code_hash": code_hash.hex(),
                        "balance": str(bal),
                        "name": meta["name"], "root_name": meta["root_name"],
                        "verified": meta["verified"], "verified_by": meta["verified_by"],
                        "source": meta["source"], "artifact": meta["artifact"]})
        # 根合约在前，未登记合约在后；组内按部署高度倒序，避免“壳”抢在真合约前面。
        out.sort(key=lambda row: (0 if row["verified"] else 1, -int(row["created"])))
        return out

    def contract_download(self, q: str, kind: str) -> dict:
        """给前端下载按钮准备原始字节；不把套壳合约伪装成根合约。"""
        try:
            id32 = did_trc.parse_did(q) if q.startswith("did:trc:") else bytes.fromhex(q)
        except ValueError:
            return {"error": "invalidDid"}
        rec = self.contracts.get(id32.hex())
        if rec is None:
            return {"error": "contract not found"}
        meta = self._contract_meta(id32, rec)
        name = meta["name"] or "unverified"
        safe = "".join(ch for ch in name if ch.isalnum() or ch in "-_") or "contract"
        suffix = did_trc.did_from_id32(id32)[-8:]
        if kind == "code":
            return {"bytes": bytes.fromhex(rec["code"]),
                    "filename": f"{safe}-{suffix}.bin",
                    "ctype": "application/octet-stream"}
        if kind == "source":
            source = meta["source"]
            text = self.contract_artifacts.source_text(source)
            if text is None:
                return {"error": "source not found"}
            return {"bytes": text.encode("utf-8"),
                    "filename": os.path.basename(source) or f"{safe}.sol",
                    "ctype": "text/plain"}
        if kind == "artifact":
            entry = self.contract_artifacts.match(bytes.fromhex(rec["code"]))
            payload = {
                "name": meta["name"],
                "verified": meta["verified"],
                "verified_by": meta["verified_by"],
                "did": did_trc.did_from_id32(id32),
                "id32": id32.hex(),
                "deployer": rec.get("deployer", ""),
                "created": rec.get("created", 0),
                "code": rec["code"],
                "code_hash": hashlib.sha256(bytes.fromhex(rec["code"])).hexdigest(),
                "abi": meta["abi"],
                "source": meta["source"],
            }
            if entry:
                payload["bytecode"] = entry["bytecode"]
                payload["deployed"] = entry["deployed"]
                payload["immutableReferences"] = entry["refs"]
            return {"bytes": json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
                    "filename": f"{safe}-{suffix}.json",
                    "ctype": "application/json"}
        return {"error": "unknown download kind"}

    def _tx_kind(self, tx: dict, from_id: bytes, to_id: bytes) -> str:
        deploy_did = did_trc.did_from_id32(self.contract_id32(from_id, tx["nonce"]))
        if tx["to_did"] == deploy_did and to_id.hex() not in self.contracts:
            return "deploy"
        if to_id.hex() in self.contracts:
            return "call"
        return "transfer"

    def _alias_map(self) -> dict:
        m = {}
        for id32 in self.state.accounts:
            m[self.evm_alias(did_trc.did_from_id32(id32))] = id32
        for id32hex, rec in self.contracts.items():
            id32 = bytes.fromhex(id32hex)
            alias = (bytes.fromhex(rec["alias"]) if rec.get("alias")
                     else self.evm_alias(did_trc.did_from_id32(id32)))
            m[alias] = id32
        return m

    def _pqverify(self, id32: bytes, digest: bytes, sig: bytes, pub: bytes) -> bool:
        if not pub:
            item = self.state.keys.get(id32)
            if item is None:
                return False
            pub = item[0]
        else:
            try:
                if did_trc.id32_of(pub) != id32:
                    return False
            except ValueError:
                return False
        try:
            return ml_dsa.verify(pub, digest, sig, CTX)
        except Exception:
            return False

    def _contract_alias(self, id32: bytes, rec: dict) -> bytes:
        if rec.get("alias"):
            return bytes.fromhex(rec["alias"])
        return self.evm_alias(did_trc.did_from_id32(id32))

    def _commit_host(self, host, amap, height: int):
        # EVM 内 CREATE/CREATE2 产生的新账户：链上给一个确定性 id32，并记住别名
        for alias, code in list(host.codes.items()):
            if not code or alias in amap:
                continue
            id32 = hashlib.sha256(b"TRC:CREATE:" + alias).digest()
            amap[alias] = id32
            self.contracts[id32.hex()] = {"code": code.hex(), "alias": alias.hex(),
                                          "created": height, "deployer": ""}
        for alias, (bal, nonce) in host.accounts.items():
            id32 = amap.get(alias)
            if id32 is None:
                continue
            code_hash = hashlib.sha256(host.codes[alias]).digest() if alias in host.codes else v4.ZERO32
            self.state.accounts[id32] = (bal, nonce, code_hash)
        # 存储与自毁：以 host 里的别名视图为准
        for id32hex, rec in list(self.contracts.items()):
            id32 = bytes.fromhex(id32hex)
            alias = self._contract_alias(id32, rec)
            if alias in host.codes:
                self.state.storage[id32] = dict(host.storage.get(alias, {}))
            else:                                  # SELFDESTRUCT：代码已消失
                self.contracts.pop(id32hex, None)
                self.state.storage.pop(id32, None)
                bal, nonce, _c = self.state.accounts.get(id32, (0, 0, v4.ZERO32))
                self.state.accounts[id32] = (bal, nonce, v4.ZERO32)

    def _run_contract(self, tx, from_id, to_id, data, kind, height):
        amap = self._alias_map()
        from_alias = self.evm_alias(tx["from_did"])
        to_alias = self.evm_alias(tx["to_did"])
        amap[from_alias] = from_id
        amap[to_alias] = to_id
        accounts = {}
        for alias, id32 in amap.items():
            bal, nonce, _c = self.state.accounts.get(id32, (0, 0, v4.ZERO32))
            accounts[alias] = [bal, nonce]
        codes = {}
        for id32hex, rec in self.contracts.items():
            id32 = bytes.fromhex(id32hex)
            codes[self.evm_alias(did_trc.did_from_id32(id32))] = bytes.fromhex(rec["code"])
        storage = {}
        for id32, slots in self.state.storage.items():
            storage[self.evm_alias(did_trc.did_from_id32(id32))] = dict(slots)
        host = Host(codes, storage, accounts, trc_keccak.keccak256,
                    chain_id=CHAIN_ID, timestamp=height, number=height,
                    coinbase=self.evm_alias(self.did), gas_limit=tx["gas_limit"],
                    gas_price=v4.COEFFICIENT, origin=from_alias,
                    blockhash=self._evm_blockhash, pqverify=self._pqverify)
        snap = host.snapshot()
        if kind == "deploy":
            r = EVM(data, b"", address=to_alias, caller=from_alias,
                    value=tx["amount"], host=host).run()
            gas = DEPLOY_BASE + r["gas_used"]
            if not r["ok"] or len(r["output"]) > MAX_CODE:
                host.revert(snap)
                return False, gas, r.get("output", b""), r.get("error") or "code too large"
            code = r["output"]
            host.set_code(to_alias, code)
            self.contracts[to_id.hex()] = {"code": code.hex(), "created": height,
                                           "alias": to_alias.hex(),
                                           "deployer": tx["from_did"]}
            self._commit_host(host, amap, height)
            bal, _n, _c = self.state.accounts.get(to_id, (0, 0, v4.ZERO32))
            self.state.accounts[to_id] = (bal, 1, hashlib.sha256(code).digest())
            return True, gas, b"", ""

        r = EVM(None, data, address=to_alias, caller=from_alias,
                value=tx["amount"], host=host).run()
        gas = CALL_BASE + r["gas_used"]
        if not r["ok"]:
            host.revert(snap)
            return False, gas, r.get("output", b""), r.get("error") or "revert"
        self._commit_host(host, amap, height)
        return True, gas, r.get("output", b""), ""

    def _evm_blockhash(self, n):
        n = int(n)
        if 0 <= n < len(self.blocks):
            return bytes.fromhex(self.blocks[n]["hash"])
        return b"\0" * 32

    def eth_call(self, to_hex: str, data_hex: str) -> dict:
        """只读 eth_call：按 EVM 别名找合约 DID，在独立 Host 上执行，不提交状态。"""
        try:
            alias = bytes.fromhex(to_hex.removeprefix("0x"))
            data = bytes.fromhex(data_hex.removeprefix("0x")) if data_hex else b""
        except ValueError:
            return {"error": "bad_hex"}
        amap = self._alias_map()
        id32 = amap.get(alias)
        if id32 is None or id32.hex() not in self.contracts:
            return {"error": "contract not found"}
        accounts = {}
        for a, i in amap.items():
            bal, nonce, _c = self.state.accounts.get(i, (0, 0, v4.ZERO32))
            accounts[a] = [bal, nonce]
        codes = {}
        for id32hex, rec in self.contracts.items():
            i = bytes.fromhex(id32hex)
            codes[self.evm_alias(did_trc.did_from_id32(i))] = bytes.fromhex(rec["code"])
        storage = {}
        for i, slots in self.state.storage.items():
            storage[self.evm_alias(did_trc.did_from_id32(i))] = dict(slots)
        host = Host(codes, storage, accounts, trc_keccak.keccak256,
                    chain_id=CHAIN_ID, timestamp=self.height, number=self.height,
                    coinbase=self.evm_alias(self.did), gas_limit=30_000_000,
                    gas_price=v4.COEFFICIENT, origin=alias,
                    blockhash=self._evm_blockhash, pqverify=self._pqverify)
        r = EVM(None, data, address=alias, caller=alias, host=host, read_only=True).run()
        if not r["ok"]:
            return {"error": r.get("error") or "revert", "output": r.get("output", b"").hex()}
        return {"ok": True, "output": r.get("output", b"").hex(), "gas_used": r["gas_used"]}

    def submit(self, tx: dict, sig_hex: str, from_pubkey_hex: str = "") -> dict:
        tx = self._normalize_tx(tx)
        try:
            sig = bytes.fromhex(sig_hex)
            pub = bytes.fromhex(from_pubkey_hex) if from_pubkey_hex else b""
        except ValueError:
            return {"error": "bad_hex"}

        ok, why = self._check_tx(tx, sig, pub)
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

    def _check_tx(self, tx: dict, sig: bytes, pub: bytes):
        if tx.get("version", v4.VERSION) != v4.VERSION:
            return False, "bad_version"
        if tx.get("chain_id", CHAIN_ID) != CHAIN_ID:
            return False, "bad_chain_id"
        try:
            from_id = did_trc.parse_did(tx["from_did"])
        except (ValueError, KeyError):
            return False, "bad_from_did"
        to_did = tx.get("to_did", "")
        if to_did == v4.SYSTEM_DID:
            return False, "system_not_supported"
        try:
            to_id = did_trc.parse_did(to_did)
        except ValueError:
            return False, "bad_to_did"

        known = self.state.pubkey_of(from_id)
        if known is None:
            if len(pub) != v4.MAX_PUBKEY_LEN:
                return False, "missing_pubkey"
            if did_trc.id32_of(pub) != from_id:
                return False, "pubkey_mismatch"
            sender_pub = pub
        else:
            if pub and pub != known:
                return False, "pubkey_conflict"
            sender_pub = known

        if not ml_dsa.verify(sender_pub, v4.tx_sig_payload(tx), sig, CTX):
            return False, "bad_signature"
        if tx["nonce"] != self.state.nonce_of(from_id):
            return False, "bad_nonce"
        if tx["gas_price"] < v4.COEFFICIENT:
            return False, "gas_price_too_low"
        try:
            data = bytes.fromhex(tx["data"]) if tx.get("data") else b""
        except ValueError:
            return False, "bad_data"

        kind = self._tx_kind(tx, from_id, to_id)
        if kind == "transfer" and data:
            return False, "data_not_supported"
        min_gas = {"transfer": v4.GAS_TRANSFER,
                   "deploy": DEPLOY_BASE, "call": CALL_BASE}[kind]
        if tx["gas_limit"] < min_gas:
            return False, "gas_limit_too_low"
        if self.state.balance_of(from_id) < tx["amount"] + tx["gas_limit"] * v4.COEFFICIENT:
            return False, "insufficient_balance"
        return True, ""

    def _apply_tx(self, tx: dict, sig: bytes, pub: bytes, height: int):
        ok, why = self._check_tx(tx, sig, pub)
        if not ok:
            return False, why, 0, 0, b""
        from_id = did_trc.parse_did(tx["from_did"])
        to_id = did_trc.parse_did(tx["to_did"])
        if from_id not in self.state.keys:
            self.state.keys[from_id] = (pub, v4.ALGO_ML_DSA_65, height)

        kind = self._tx_kind(tx, from_id, to_id)
        if kind == "transfer":
            fee = v4.GAS_TRANSFER * v4.COEFFICIENT
            bal, nonce, code = self.state.accounts[from_id]
            self.state.accounts[from_id] = (bal - tx["amount"] - fee, nonce + 1, code)
            tbal, tnonce, tcode = self.state.accounts.get(to_id, (0, 0, v4.ZERO32))
            self.state.accounts[to_id] = (tbal + tx["amount"], tnonce, tcode)
            return True, "", v4.GAS_TRANSFER, fee, b""

        data = bytes.fromhex(tx["data"]) if tx.get("data") else b""
        okc, gas, output, err = self._run_contract(tx, from_id, to_id, data, kind, height)
        gas = min(int(gas), int(tx["gas_limit"]))
        fee = gas * v4.COEFFICIENT
        bal, nonce, code = self.state.accounts[from_id]
        self.state.accounts[from_id] = (bal - fee, nonce + 1, code)
        return okc, ("" if okc else err), gas, fee, output

    def mine(self):
        if not self.mempool:
            return {"error": "mempool empty"}
        height = self.height + 1
        accepted, rejected = [], []
        total_gas = 0
        total_fee = 0
        for env in sorted(self.mempool, key=lambda e: (e["tx"]["from_did"], e["tx"]["nonce"])):
            tx = env["tx"]
            pub = bytes.fromhex(env["from_pubkey"]) if env["from_pubkey"] else b""
            ok, why, gas, fee, output = self._apply_tx(tx, bytes.fromhex(env["sig"]), pub, height)
            env["gas_used"] = gas
            env["fee"] = fee
            total_gas += gas
            total_fee += fee
            if output:
                env["output"] = output.hex()
            if ok:
                env["status"] = "success"
                accepted.append(env)
            else:
                env["status"] = "failed"
                env["error"] = why
                rejected.append(env)

        bal, nonce, code = self.state.accounts.get(self.id32, (0, 0, v4.ZERO32))
        self.state.accounts[self.id32] = (bal + total_fee, nonce, code)

        included = accepted + rejected
        header = {"version": v4.VERSION, "chain_id": CHAIN_ID, "height": height,
                  "parent_hash": self.head["hash"], "tick": height,
                  "tx_root": v4.tx_root([bytes.fromhex(e["txid"]) for e in
                                         sorted(included, key=lambda e: e["txid"])]).hex(),
                  "state_root": self.state.state_root().hex(),
                  "registry_root": self.registry_root().hex(),
                  "checkin_root": v4.EMPTY_ROOT.hex(),
                  "gas_used": total_gas,
                  "proposer_slot": 0, "round": 0}
        bh = self._block_hash(header)
        block = {"header": header, "hash": bh.hex(),
                 "sig": self._sign(v4.block_sig_payload(bh)).hex(),
                 "txs": included, "seen_at": self._now()}
        self.blocks.append(block)
        self.mempool = []
        self.save()
        return {"height": height, "hash": bh.hex(), "txs": len(accepted),
                "failed": len(rejected), "gas_used": total_gas}
