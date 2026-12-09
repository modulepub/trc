"""v4.4 devnode 自检：DID 账户、首用公钥、出块、RPC 与 DID 解析。"""
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "refimpl"))
sys.path.insert(0, HERE)

import did_trc
import ml_dsa
import trc_v4 as v4
import chain_v4
import server_v4

S = 10 ** 18
CTX = b"TRC-v1"
ok = bad = 0


def check(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
        print(f"  PASS  {name}")
    else:
        bad += 1
        print(f"  FAIL  {name}\n        got  {got}\n        want {want}")


def wallet(byte: int):
    pk, sk = ml_dsa.keygen(bytes([byte]) * 32)
    return pk, sk, did_trc.did_of(pk)


def sign_digest(sk, digest_hex):
    return ml_dsa.sign(sk, bytes.fromhex(digest_hex), CTX).hex()


def rpc(port, method, params=None):
    body = json.dumps({"method": method, "params": params or {}}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/rpc", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def http_get(port, path):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


tmp = tempfile.mkdtemp(prefix="trc-v4-")
seed_hex = "11" * 32
chain = chain_v4.ChainV4(data_dir=tmp, auto_mine=True, seed_hex=seed_hex)

print("== V10 创世 ==")
st = chain.status()
check("V10 版本", st["version"], 2)
check("V10 链号", st["chain_id"], 7001)
check("V10 初始高度", st["height"], 0)
check("V10 验证者 DID 由公钥导出", st["validator_did"], did_trc.did_of(bytes.fromhex(st["validator_pubkey"])))
check("V10 创世余额", chain.account(chain.did)["balance"], str(chain_v4.GENESIS_BALANCE))
check("V10 创世块无交易", chain.blocks[0]["txs"], [])

pk_a, sk_a, did_a = wallet(0xA1)
pk_b, sk_b, did_b = wallet(0xB2)

print("== V11 打币与转账 ==")
prep = chain.prepare(chain.did, did_a, 100 * S)
check("V11 prepare 返回摘要", len(prep["digest"]), 64)
sig = sign_digest(chain.sk, prep["digest"])
res = chain.submit(prep["tx"], sig, "")
check("V11 打币入块", (res["ok"], res["block"]["height"]), (True, 1))
check("V11 到账", chain.account(did_a)["balance"], str(100 * S))
check("V11 手续费扣自验证者",
      chain.account(chain.did)["balance"],
      str(chain_v4.GENESIS_BALANCE - 100 * S))
check("V11 出块 gas", chain.find_block("1")["header"]["gas_used"], v4.GAS_TRANSFER)
check("V11 打币不写 0x09", chain.account(did_a)["pubkey"], "")

prep = chain.prepare(did_a, did_b, 10 * S)
sig = sign_digest(sk_a, prep["digest"])
res = chain.submit(prep["tx"], sig, pk_a.hex())
check("V11 首用转账入块", (res["ok"], res["block"]["height"]), (True, 2))
check("V11 A 余额", chain.account(did_a)["balance"],
      str(90 * S - int(chain_v4.FEE)))
check("V11 B 余额", chain.account(did_b)["balance"], str(10 * S))
check("V11 写入 0x09 公钥叶", chain.account(did_a)["pubkey"], pk_a.hex())

prep = chain.prepare(did_a, did_b, 0)
sig = sign_digest(sk_a, prep["digest"])
res = chain.submit(prep["tx"], sig, "")
check("V11 次笔省略公钥", res["ok"], True)
check("V11 高度继续增长", chain.height, 3)

print("== V12 拒绝路径 ==")
check("V12 重放（nonce 已用）", chain.submit(prep["tx"], sig, "")["error"], "bad_nonce")
prep2 = chain.prepare(did_a, did_b, 0)
sig2 = sign_digest(sk_a, prep2["digest"])
check("V12 公钥与 DID 不符", chain.submit(prep2["tx"], sig2, pk_b.hex())["error"],
      "pubkey_conflict")
tampered = dict(prep2["tx"], amount=5 * S)
check("V12 改金额签名失效", chain.submit(tampered, sig2, "")["error"], "bad_signature")
check("V12 非法 DID", chain.account("did:trc:zzz")["error"], "invalidDid")

print("== V13 查询与解析 ==")
doc = chain.did_document(did_a)
check("V13 DID 文档 id", doc["didDocument"]["id"], did_a)
check("V13 公钥算法", doc["didDocument"]["verificationMethod"][0]["publicKeyJwk"]["alg"], "ML-DSA-65")
check("V13 未上链 DID notFound",
      chain.did_document("did:trc:zQmUiNo62q6WwfsCNYJgr3pM89h8KyXMDFfBVwajoFbqnJv")
      ["didResolutionMetadata"]["error"], "notFound")
txs = chain.txs_list(10)
check("V13 交易列表非空", len(txs) >= 3, True)
first = chain.find_tx(txs[-1]["txid"])
check("V13 按 txid 查交易", first["height"], txs[-1]["height"])
check("V13 按高度查块", chain.find_block("1")["header"]["height"], 1)

print("== V14 重启可复现 ==")
chain2 = chain_v4.ChainV4(data_dir=tmp, auto_mine=True, seed_hex=seed_hex)
check("V14 高度一致", chain2.height, chain.height)
check("V14 状态根一致", chain2.head["header"]["state_root"], chain.head["header"]["state_root"])
check("V14 DID 一致", chain2.did, chain.did)

print("== V15 HTTP / RPC / DID ==")
srv = server_v4.make_server(chain2, "127.0.0.1", 0)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

code, body = http_get(port, "/health")
health = json.loads(body)
check("V15 /health", (code, health["ok"], health["version"], health["height"]),
      (200, True, 2, chain.height))

check("V15 /rpc status", rpc(port, "status")["version"], 2)
check("V15 /rpc account", rpc(port, "account", {"q": did_a})["balance"],
      chain.account(did_a)["balance"])

code, body = http_get(port, "/did/" + did_a)
check("V15 /did 状态码", code, 200)
check("V15 /did 文档", json.loads(body)["didDocument"]["id"], did_a)
code, body = http_get(port, "/did/did:trc:zQmUiNo62q6WwfsCNYJgr3pM89h8KyXMDFfBVwajoFbqnJv")
check("V15 /did 未上链 notFound", json.loads(body)["didResolutionMetadata"]["error"], "notFound")
check("V15 未知路径 404", http_get(port, "/nope")[0], 404)

pk_c, sk_c, did_c = wallet(0xC3)
prep = rpc(port, "prepare", {"from": chain2.did, "to": did_c, "amount": 7 * S})
sig = sign_digest(chain2.sk, prep["digest"])
res = rpc(port, "submit", {"tx": prep["tx"], "sig": sig, "from_pubkey": ""})
check("V15 RPC 打币", res["ok"], True)
check("V15 打币后余额", rpc(port, "account", {"q": did_c})["balance"], str(7 * S))
check("V15 RPC 未知方法", rpc(port, "nope")["error"], "unknown method: nope")

print("== V16 创世参数 / 验证者 / 验签 / 浏览页 ==")
import hashlib

params = rpc(port, "params")
check("V16 密码套件", params["params"]["crypto_suite"], "ML-DSA-65")
check("V16 DID 方法", params["params"]["did_method"], "trc")
check("V16 创世哈希", params["genesis_hash"], chain2.blocks[0]["hash"])
check("V16 块 gas 上限", params["params"]["block_gas_limit"], v4.BLOCK_GAS_LIMIT)

vals = rpc(port, "validators")
check("V16 验证者数量", len(vals["validators"]), 1)
check("V16 验证者 DID", vals["validators"][0]["did"], chain2.did)
check("V16 身份表根", vals["registry_root"], chain2.head["header"]["registry_root"])

digest = hashlib.sha256(b"TRC v4.4 check_sig").digest()
sig_hex = ml_dsa.sign(chain2.sk, digest, CTX).hex()
check("V16 check_sig 通过",
      rpc(port, "check_sig", {"pubkey": chain2.pk.hex(), "digest": digest.hex(),
                              "sig": sig_hex}), {"ok": True})
check("V16 check_sig 换摘要失败",
      rpc(port, "check_sig", {"pubkey": chain2.pk.hex(),
                              "digest": hashlib.sha256(b"x").hexdigest(),
                              "sig": sig_hex})["ok"], False)

gpath = os.path.join(tmp, "genesis-v4.json")
gdoc = json.load(open(gpath, encoding="utf-8"))
check("V16 创世文件哈希", gdoc["genesis_hash"], chain2.blocks[0]["hash"])
check("V16 创世文件参数", gdoc["params"]["crypto_suite"], "ML-DSA-65")
check("V16 创世文件分配", len(gdoc["alloc"]), 1)

code, body = http_get(port, "/")
check("V16 浏览页状态码", code, 200)
check("V16 浏览页内容", b"TRC" in body and b"v4.4" in body, True)
check("V16 项目地址链接", b"https://github.com/modulepub/trc" in body, True)
check("V16 文档入口 module.pub", b"https://module.pub" in body, True)
check("V16 后量子说明", b"ML-DSA-65" in body and b"NIST FIPS 204" in body, True)
check("V16 /status", json.loads(http_get(port, "/status")[1])["version"], 2)

print("== V17 分页与账户历史 ==")
acc_a = rpc(port, "account", {"q": did_a})
check("V17 账户历史条数", len(acc_a["history"]), 3)
check("V17 历史含转入", any(h["direction"] == "in" for h in acc_a["history"]), True)
check("V17 历史含转出", any(h["direction"] == "out" for h in acc_a["history"]), True)
page = rpc(port, "blocks", {"limit": 2, "offset": 1})
check("V17 区块分页", [b["height"] for b in page["blocks"]], [3, 2])
check("V17 区块总数", page["total"], chain2.height + 1)
tpage = rpc(port, "txs", {"limit": 1, "offset": 1})
check("V17 交易分页", len(tpage["txs"]), 1)
check("V17 交易总数", tpage["total"], 4)

print("== V18 合约：部署、调用、存储、revert ==")
STORE_INIT = "6007600c60003960076000f3" + "60003560005500"   # runtime: SSTORE(0, calldata[0])
REVERT_INIT = "6001600c60003960016000f3" + "fe"              # runtime: INVALID

fund = chain2.prepare(chain2.did, did_a, 300 * S)
fund_sig = ml_dsa.sign(chain2.sk, bytes.fromhex(fund["digest"]), CTX)
check("V18 补钱", chain2.submit(fund["tx"], fund_sig.hex(), "")["ok"], True)


def send_chain(tx):
    digest = v4.tx_sig_payload(chain2._normalize_tx(tx))
    sig = ml_dsa.sign(sk_a, digest, CTX)
    return chain2.submit(tx, sig.hex(), pk_a.hex())


def tx_to(nonce, to_did, data_hex, gas=30000):
    return {"version": 2, "chain_id": 7001, "nonce": nonce,
            "from_did": did_a, "to_did": to_did, "amount": 0,
            "gas_limit": gas, "gas_price": v4.COEFFICIENT, "data": data_hex}


nonce = chain2.state.nonce_of(did_trc.parse_did(did_a))
store_did = chain2.contract_did_of(did_a, nonce)
r = send_chain(tx_to(nonce, store_did, STORE_INIT, 120000))
check("V18 部署", (r["ok"], r["block"]["failed"]), (True, 0))
info = chain2.contract_info(store_did)
check("V18 代码大小", info["code_size"], 7)
check("V18 合约进列表", len(chain2.contracts_list()), 1)
check("V18 code_hash 进账户叶",
      info["code_hash"], chain2.account(store_did)["code_hash"])

root_before = chain2.head["header"]["state_root"]
nonce = chain2.state.nonce_of(did_trc.parse_did(did_a))
r = send_chain(tx_to(nonce, store_did, (42).to_bytes(32, "big").hex()))
check("V18 调用写存储", r["ok"], True)
storage = chain2.contract_info(store_did)["storage"]
check("V18 存储槽 0", list(storage.values()), ["0x" + (42).to_bytes(32, "big").hex()])
check("V18 状态根变化", chain2.head["header"]["state_root"] == root_before, False)

nonce = chain2.state.nonce_of(did_trc.parse_did(did_a))
r = send_chain(tx_to(nonce, store_did, (43).to_bytes(32, "big").hex()))
check("V18 覆盖存储", list(chain2.contract_info(store_did)["storage"].values()),
      ["0x" + (43).to_bytes(32, "big").hex()])

nonce = chain2.state.nonce_of(did_trc.parse_did(did_a))
revert_did = chain2.contract_did_of(did_a, nonce)
r = send_chain(tx_to(nonce, revert_did, REVERT_INIT, 120000))
check("V18 部署 revert 合约", r["ok"], True)

nonce = chain2.state.nonce_of(did_trc.parse_did(did_a))
bal_before = chain2.account(did_a)["balance"]
r = send_chain(tx_to(nonce, revert_did, "00", 30000))
check("V18 revert 交易可提交入块", r["ok"], True)
check("V18 失败交易入块且标 failed",
      r["block"]["failed"], 1)
txs = chain2.txs_list(5)
check("V18 失败状态", txs[0]["status"], "failed")
check("V18 失败也扣 gas", int(chain2.account(did_a)["balance"]) < int(bal_before), True)
check("V18 revert 不写存储", chain2.contract_info(revert_did)["storage"], {})
check("V18 RPC 合约列表", len(rpc(port, "contracts")["contracts"]), 2)
check("V18 RPC 合约详情", rpc(port, "contract", {"q": store_did})["code_size"], 7)

print("== V19 状态承诺与可复算 ==")
check("V19 区块头状态根 = 重算状态根",
      chain2.head["header"]["state_root"], chain2.state.state_root().hex())
check("V19 区块哈希可复算", chain2.head["hash"],
      v4.block_hash(chain2._header_bytes(chain2.head["header"])).hex())
info2 = chain2.contract_info(store_did)
check("V19 code_hash = sha256(代码)",
      hashlib.sha256(bytes.fromhex(info2["code"])).hexdigest(), info2["code_hash"])

signed = next(t for t in chain2.txs_list(50) if t["from"] == did_a)
rec = chain2.find_tx(signed["txid"])
check("V19 交易签名可复算",
      ml_dsa.verify(pk_a, v4.tx_sig_payload(rec["tx"]), bytes.fromhex(rec["sig"]), CTX), True)
check("V19 存储叶影响状态根", info2["storage"] != {}, True)

print("== V20 PQVERIFY 与 EVM 内 CREATE ==")
fund = chain2.prepare(chain2.did, did_a, 300 * S)
fund_sig = ml_dsa.sign(chain2.sk, bytes.fromhex(fund["digest"]), CTX)
check("V20 补钱", chain2.submit(fund["tx"], fund_sig.hex(), "")["ok"], True)


def init_wrapper(runtime: bytes) -> bytes:
    n = len(runtime)
    return bytes([0x60, n, 0x60, 0x0c, 0x60, 0x00, 0x39,
                  0x60, n, 0x60, 0x00, 0xf3]) + runtime


def precompile_runner(addr_int, out_size):
    code = b"\x36\x60\x00\x60\x00\x37"
    code += bytes([0x60, out_size, 0x60, 0x00]) + b"\x36" + bytes([0x60, 0x00])
    code += bytes([0x73]) + addr_int.to_bytes(20, "big") + b"\x5a\xfa\x50"
    code += bytes([0x60, out_size, 0x60, 0x00, 0xf3])
    return code


def deploy_runtime(runtime, gas=200000):
    nonce = chain2.state.nonce_of(did_trc.parse_did(did_a))
    cdid = chain2.contract_did_of(did_a, nonce)
    r = send_chain(tx_to(nonce, cdid, init_wrapper(runtime).hex(), gas))
    return r, cdid


r, verifier = deploy_runtime(precompile_runner(0x100, 32))
check("V20 部署 PQVERIFY 调用器", r["ok"], True)

digest = hashlib.sha256(b"TRC v4.4 PQVERIFY").digest()
sig = ml_dsa.sign(sk_a, digest, CTX)
id_a = did_trc.id32_of(pk_a)
pq_input = (id_a + digest + len(sig).to_bytes(2, "big") + sig
            + len(pk_a).to_bytes(2, "big") + pk_a)
nonce = chain2.state.nonce_of(did_trc.parse_did(did_a))
r = send_chain(tx_to(nonce, verifier, pq_input.hex(), 60000))
txid = r["txid"]
out = chain2.find_tx(txid)["output"]
check("V20 PQVERIFY 通过", out, "00" * 31 + "01")

bad_input = (id_a + hashlib.sha256(b"other").digest() + len(sig).to_bytes(2, "big") + sig
             + len(pk_a).to_bytes(2, "big") + pk_a)
nonce = chain2.state.nonce_of(did_trc.parse_did(did_a))
r = send_chain(tx_to(nonce, verifier, bad_input.hex(), 60000))
check("V20 PQVERIFY 摘要不符", chain2.find_tx(r["txid"])["output"], "00" * 32)

child_runtime = b"\x00"
child_init = init_wrapper(child_runtime)
body = bytes([0x60, len(child_init), 0x60, 18, 0x60, 0x00, 0x39,
              0x60, len(child_init), 0x60, 0x00, 0x60, 0x00, 0xf0,
              0x60, 0x00, 0x55, 0x00])
factory = body + child_init
before = len(chain2.contracts_list())
r, factory_did = deploy_runtime(factory)
check("V20 部署工厂合约", r["ok"], True)
nonce = chain2.state.nonce_of(did_trc.parse_did(did_a))
r = send_chain(tx_to(nonce, factory_did, "", 60000))
check("V20 EVM 内 CREATE", r["ok"], True)
after = chain2.contracts_list()
check("V20 子合约入册", len(after), before + 2)
check("V20 子合约有代码", min(c["code_size"] for c in after), 1)

srv.shutdown()
srv.server_close()

print(f"\n合计 PASS {ok} / FAIL {bad}")
sys.exit(0 if bad == 0 else 1)
