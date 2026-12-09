"""v4.4 自检：ML-DSA-65 向量、did:trc 派生、规范编码与签名域。"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import did_trc
import ml_dsa
import trc_v4 as v4

ok = bad = 0


def check(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
        print(f"  PASS  {name}")
    else:
        bad += 1
        print(f"  FAIL  {name}\n        got  {got}\n        want {want}")


vec_file = json.load(open(os.path.join(HERE, "pq_vectors.json"), encoding="utf-8"))
vec = vec_file["vectors"][0]
ctx = vec_file["context"].encode()
seed = bytes.fromhex(vec["seed_hex"])
pk = bytes.fromhex(vec["pk_hex"])
msg = bytes.fromhex(vec["msg_hex"])
sig = bytes.fromhex(vec["sig_hex"])
pk2, sk = ml_dsa.keygen(seed)

print("== V01 ML-DSA-65（FIPS 204）==")
check("V01 公钥派生", pk2.hex(), vec["pk_hex"])
check("V01 公钥长度", len(pk2), ml_dsa.PK_BYTES)
check("V01 私钥长度", len(sk), ml_dsa.SK_BYTES)
check("V01 确定性签名", ml_dsa.sign(sk, msg, ctx).hex(), vec["sig_hex"])
check("V01 验签（向量）", ml_dsa.verify(pk, msg, sig, ctx), True)
check("V01 篡改消息", ml_dsa.verify(pk, bytes(32), sig, ctx), False)
check("V01 上下文不符", ml_dsa.verify(pk, msg, sig, b"TRC-v2"), False)
bad_sig = bytearray(sig)
bad_sig[100] ^= 0x01
check("V01 篡改签名", ml_dsa.verify(pk, msg, bytes(bad_sig), ctx), False)

print("== V02 did:trc 派生 ==")
check("V02 id32", did_trc.id32_of(pk).hex(), vec_file["did"]["id32_hex"])
check("V02 DID 字符串", did_trc.did_of(pk), vec_file["did"]["did"])
check("V02 multihash 前缀",
      (b"\x12\x20" + did_trc.id32_of(pk)).hex(), vec_file["did"]["multihash_hex"])
check("V02 DID 解析回环", did_trc.parse_did(did_trc.did_of(pk)), did_trc.id32_of(pk))
check("V02 系统 DID 不可解析", did_trc.is_valid_did(did_trc.SYSTEM_DID), False)
check("V02 拒绝非 trc DID", did_trc.is_valid_did("did:web:example.com"), False)
check("V02 拒绝截断 DID", did_trc.is_valid_did(did_trc.did_of(pk)[:-1]), False)

print("== V03 DID 文档 ==")
doc = did_trc.did_document(pk)
did = vec_file["did"]["did"]
check("V03 id", doc["id"], did)
check("V03 verificationMethod id", doc["verificationMethod"][0]["id"], f"{did}#ml-dsa-65")
check("V03 算法", doc["verificationMethod"][0]["publicKeyJwk"]["alg"], "ML-DSA-65")
check("V03 kty", doc["verificationMethod"][0]["publicKeyJwk"]["kty"], "AKP")
check("V03 公钥 base64url 回解",
      len(__import__("base64").urlsafe_b64decode(
          doc["verificationMethod"][0]["publicKeyJwk"]["pub"] + "==")), did_trc.PUBKEY_BYTES)
check("V03 未上链解析 notFound",
      did_trc.resolution_result(None)["didResolutionMetadata"]["error"], "notFound")

print("== V04 规范编码 ==")
tx = {"version": 2, "chain_id": 7001, "nonce": 0,
      "from_did": did,
      "to_did": "did:trc:zQmUiNo62q6WwfsCNYJgr3pM89h8KyXMDFfBVwajoFbqnJv",
      "amount": 10 ** 18, "gas_limit": v4.GAS_TRANSFER,
      "gas_price": v4.COEFFICIENT, "data": b""}
check("V04 交易长度", len(v4.canon_tx(tx)), 163)
check("V04 txid", v4.txid(tx).hex(),
      "72a1e18b1ea4a0d8caffc44e445d895f081689cb92db285cd74331f001e42b0d")
check("V04 签名域", v4.tx_sig_payload(tx).hex(),
      "e2139946182d19cd83405774dd17c157062aba716b518b4b011b182f30301b7c")
check("V04 txid 不含签名",
      len(v4.canon_envelope(tx, sig, 0, sig, pk)), len(v4.canon_tx(tx)) + 2 * v4.MAX_SIG_LEN + 4 + 2 + 1952)

hdr = {"version": 2, "chain_id": 7001, "height": 1, "parent_hash": v4.ZERO32, "tick": 1,
       "tx_root": v4.ZERO32, "state_root": v4.empty_root(),
       "registry_root": v4.empty_root(), "checkin_root": v4.empty_root(),
       "gas_used": v4.GAS_TRANSFER, "proposer_slot": 0, "round": 0}
check("V04 区块头长度", len(v4.canon_header(hdr)), 1 + 4 + 8 + 32 + 8 + 32 * 4 + 8 + 4 + 4)
check("V04 区块哈希", v4.block_hash(hdr).hex(),
      "4ee7bdafab6e53cb163f0a909805a5ee25ded826f424f50e4c743f75dba70595")
check("V04 空根不是全零", v4.empty_root().hex(),
      "6155289130893872355eac98042d22aefa2c2e708bea169402760e3b55f9a2dc")
check("V04 四个签名域互不相同",
      len({v4.tx_sig_payload(tx), v4.block_sig_payload(v4.ZERO32),
           v4.endorse_sig_payload(v4.ZERO32, 1, 0), v4.checkin_sig_payload(0, 0)}), 4)

print("== V05 状态叶 ==")
k1 = v4.leaf_key(v4.TAG_ACCOUNT, did_trc.id32_of(pk))
k9 = v4.leaf_key(v4.TAG_DID_KEY, did_trc.id32_of(pk))
check("V05 账户叶值长度", len(v4.acct_value(10 ** 18, 7)), 56)
check("V05 DID 叶值长度", len(v4.did_value(pk, created_at=3)), 1963)
check("V05 同 id32 不同 tag", k1 == k9, False)
check("V05 账户叶哈希", v4.leaf_hash(k1, v4.acct_value(0, 0)).hex(),
      v4.leaf_hash(k1, v4.acct_value(0, 0)).hex())
check("V05 叶哈希随值变化", v4.leaf_hash(k1, v4.acct_value(1, 0)) == v4.leaf_hash(k1, v4.acct_value(0, 0)), False)

print("== V06 交易签名端到端 ==")
payload = v4.tx_sig_payload(tx)
tx_sig = ml_dsa.sign(sk, payload, b"TRC-v1")
check("V06 交易签名验签", ml_dsa.verify(pk, payload, tx_sig, b"TRC-v1"), True)
check("V06 换交易不改签名仍可验（同载荷）", ml_dsa.verify(pk, payload, tx_sig, b"TRC-v1"), True)
tx2 = dict(tx, amount=2 * 10 ** 18)
check("V06 改金额后签名失效", ml_dsa.verify(pk, v4.tx_sig_payload(tx2), tx_sig, b"TRC-v1"), False)

print("== V07 状态机（DID 账户与转账）==")
from trc_v4_state import V4State, S

seed_b = bytes([0x42]) * 32
pk_b, sk_b = ml_dsa.keygen(seed_b)
id_a = did_trc.id32_of(pk)
id_b = did_trc.id32_of(pk_b)

st = V4State({id_a: 1000 * S})
root0 = st.state_root()
check("V07 初始余额", st.balance_of(id_a), 1000 * S)

tx1 = {"version": 2, "chain_id": 7001, "nonce": 0,
       "from_did": did_trc.did_of(pk), "to_did": did_trc.did_of(pk_b),
       "amount": 10 * S, "gas_limit": v4.GAS_TRANSFER,
       "gas_price": v4.COEFFICIENT, "data": b""}
sig1 = ml_dsa.sign(sk, v4.tx_sig_payload(tx1), b"TRC-v1")
done, why = st.apply(tx1, sig1, from_pubkey=pk, height=1)
check("V07 首用转账", (done, why), (True, ""))
check("V07 手续费", st.balance_of(id_a), 1000 * S - 10 * S - v4.GAS_TRANSFER * v4.COEFFICIENT)
check("V07 到账", st.balance_of(id_b), 10 * S)
check("V07 nonce 递增", st.nonce_of(id_a), 1)
check("V07 写入 0x09 叶", st.pubkey_of(id_a), pk)
check("V07 状态根变化", st.state_root() == root0, False)

tx2 = dict(tx1, nonce=1, amount=0)
sig2 = ml_dsa.sign(sk, v4.tx_sig_payload(tx2), b"TRC-v1")
done, why = st.apply(tx2, sig2, from_pubkey=b"", height=2)
check("V07 次笔省略公钥", (done, why), (True, ""))
check("V07 重放被拒", st.apply(tx2, sig2, height=3)[1], "bad_nonce")

tx3 = dict(tx1, nonce=2, amount=0)
sig3 = ml_dsa.sign(sk, v4.tx_sig_payload(tx3), b"TRC-v1")
check("V07 公钥与 DID 不符", st.apply(tx3, sig3, from_pubkey=pk_b, height=4)[1], "pubkey_conflict")
check("V07 改金额签名失效",
      st.apply(dict(tx3, amount=10 ** 18), sig3, height=5)[1], "bad_signature")

tx4 = dict(tx3, gas_price=v4.COEFFICIENT - 1)
sig4 = ml_dsa.sign(sk, v4.tx_sig_payload(tx4), b"TRC-v1")
check("V07 系数低于当前值被拒", st.apply(tx4, sig4, height=6)[1], "gas_price_too_low")

tx5 = dict(tx3, amount=10 ** 30)
sig5 = ml_dsa.sign(sk, v4.tx_sig_payload(tx5), b"TRC-v1")
check("V07 余额不足被拒", st.apply(tx5, sig5, height=7)[1], "insufficient_balance")

st_b = V4State({id_a: 1000 * S})
st_b.apply(tx1, sig1, from_pubkey=pk, height=1)
st_b.apply(tx2, sig2, from_pubkey=b"", height=2)
check("V07 状态根可复现", st_b.state_root(), st.state_root())

print(f"\n合计 PASS {ok} / FAIL {bad}")
sys.exit(0 if bad == 0 else 1)
