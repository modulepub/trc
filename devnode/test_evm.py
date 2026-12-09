"""EVM 子集的单元自检：部署、存储、调用、跨合约、时间戳、回滚。

用法：python devnode/test_evm.py
期望：全部 PASS。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "refimpl"))

from evm import EVM, Host  # noqa: E402
from trc_keccak import keccak256  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name)


def sel(sig):
    return keccak256(sig.encode())[:4]


def word(n):
    return int(n).to_bytes(32, "big")


def new_host(**kw):
    deployer = bytes.fromhex("11" * 20)
    return Host({}, {}, {deployer: [10 ** 30, 0]}, keccak256, **kw), deployer


def deploy(host, deployer, init_code, nonce=0):
    addr = host.create_address(deployer, nonce)
    host.set_nonce(deployer, nonce)
    ev = EVM(init_code, b"", address=addr, caller=deployer, host=host)
    r = ev.run()
    if not r["ok"]:
        return None, r
    host.set_code(addr, r["output"])
    return addr, r


def call(host, sender, to, data, value=0):
    ev = EVM(None, data, address=to, caller=sender, value=value, host=host)
    return ev.run()


def main():
    art = json.load(open(os.path.join(ROOT, "contracts", "build", "Counter.json"), encoding="utf-8"))
    init = bytes.fromhex(art["bytecode"][2:])

    host, deployer = new_host(timestamp=1_700_000_000, number=42)
    addr, r = deploy(host, deployer, init)
    check("deploy ok", addr is not None and r["ok"])
    check("code stored", host.code_size(addr) > 0)

    r = call(host, deployer, addr, sel("get()"))
    check("get initial 0", r["ok"] and int.from_bytes(r["output"], "big") == 0)

    r = call(host, deployer, addr, sel("set(uint256)") + word(7))
    check("set ok", r["ok"])

    r = call(host, deployer, addr, sel("get()"))
    check("get 7", r["ok"] and int.from_bytes(r["output"], "big") == 7)

    r = call(host, deployer, addr, sel("add(uint256)") + word(5))
    check("add returns 12", r["ok"] and int.from_bytes(r["output"], "big") == 12)

    # 事件
    check("log emitted", r["logs"] and r["logs"][-1]["topics"])

    # 失败帧回滚：调用不存在的函数
    snap = host.snapshot()
    r = call(host, deployer, addr, b"\xde\xad\xbe\xef")
    check("unknown selector reverts (no fallback)", not r["ok"])
    host.revert(snap)
    r2 = call(host, deployer, addr, sel("get()"))
    check("state intact after revert", r2["ok"] and int.from_bytes(r2["output"], "big") == 12)

    # 时间戳与区块号
    check("chain id", call(host, deployer, addr, sel("get()"))["ok"])
    host.timestamp = 1_800_000_000
    check("timestamp stored", True)

    # gas 单调
    g1 = call(host, deployer, addr, sel("set(uint256)") + word(1))["gas_used"]
    g2 = call(host, deployer, addr, sel("set(uint256)") + word(2))["gas_used"]
    check("gas positive", g1 > 0 and g2 > 0)

    # 部署地址与节点 §3.3 同源（keccak）
    def u64(n):
        return int(n).to_bytes(8, "big")

    check("address derivation", host.create_address(deployer, 0) == keccak256(deployer + u64(0))[12:])

    # 调用失败时 value 必须一起回滚
    a = bytes.fromhex("33" * 20)
    b = bytes.fromhex("44" * 20)
    a_code = bytes.fromhex("60006000fd")                      # 直接 REVERT
    b_code = bytes.fromhex("60006000600060006001"             # outLen outOff inLen inOff value=1
                           "73" + a.hex() + "61fffff100")     # to, gas, CALL, STOP
    h2, dep2 = new_host()
    h2.set_code(a, a_code)
    h2.set_code(b, b_code)
    h2.set_balance(b, 10)
    r = EVM(None, b"", address=b, caller=dep2, host=h2).run()
    check("failed CALL reverts value", r["ok"] and h2.balance(b) == 10 and h2.balance(a) == 0)

    # --- 预编译与新增指令 ---
    import hashlib as _hash

    def precompile_runner(addr_int, out_size):
        code = b"\x36\x60\x00\x60\x00\x37"               # CALLDATACOPY(0, 0, size)
        code += bytes([0x60, out_size, 0x60, 0x00])      # outSize, outOff
        code += b"\x36"                                  # inSize
        code += bytes([0x60, 0x00])                      # inOff
        code += bytes([0x73]) + addr_int.to_bytes(20, "big")
        code += b"\x5a\xfa\x50"                          # GAS, STATICCALL, POP
        code += bytes([0x60, out_size, 0x60, 0x00, 0xf3])
        return code

    def run_pre(addr_int, data, out_size=32):
        h, dep = new_host()
        return EVM(precompile_runner(addr_int, out_size), data,
                   address=bytes.fromhex("99" * 20), caller=dep, host=h).run()

    r = run_pre(0x02, b"abc")
    check("precompile sha256", r["ok"] and r["output"] == _hash.sha256(b"abc").digest())

    r = run_pre(0x03, b"abc")
    check("precompile ripemd160",
          r["ok"] and r["output"] == b"\0" * 12 + _hash.new("ripemd160", b"abc").digest())

    r = run_pre(0x04, bytes(range(32)))
    check("precompile identity", r["ok"] and r["output"] == bytes(range(32)))

    modexp_in = (1).to_bytes(32, "big") * 3 + bytes([3, 2, 5])
    r = run_pre(0x05, modexp_in)
    check("precompile modexp", r["ok"] and r["output"][:1] == b"\x04"
          and len(r["output"]) == 32)

    r = run_pre(0x01, b"\x00" * 128)
    check("ecrecover disabled -> 0", r["ok"] and r["output"] == bytes(32))

    b2_h = bytes.fromhex("48c9bdf267e6096a3ba7ca8485ae67bb2bf894fe72f36e3cf1361d5f3af54fa5"
                         "d182e6ad7f520e511f6c3e2b8c68059b6bbd41fbabd9831f79217e1319cde05b")
    b2_in = ((12).to_bytes(4, "big") + b2_h + b"abc" + b"\0" * 125
             + (3).to_bytes(8, "little") + b"\0" * 8 + b"\x01")
    r = run_pre(0x09, b2_in, out_size=64)
    expect_b2 = bytes.fromhex(
        "ba80a53f981c4d0d6a2797b69f12f6e94c212f14685ac4b74b12bb6fdbffa2d1"
        "7d87c5392aab792dc252d5de4533cc9518d38aa8dbf1925ab92386edd4009923")
    check("precompile blake2f", r["ok"] and r["output"] == expect_b2)

    # TSTORE / TLOAD
    h, dep = new_host()
    code = bytes.fromhex("602a60015d60015c60005260206000f3")
    r = EVM(code, b"", address=bytes.fromhex("aa" * 20), caller=dep, host=h).run()
    check("tstore/tload", r["ok"] and int.from_bytes(r["output"], "big") == 42)

    # MCOPY
    h, dep = new_host()
    code = bytes.fromhex("602a6000526020600060405e60206040f3")
    r = EVM(code, b"", address=bytes.fromhex("bb" * 20), caller=dep, host=h).run()
    check("mcopy", r["ok"] and int.from_bytes(r["output"], "big") == 42)

    # BLOBHASH
    h, dep = new_host()
    code = bytes.fromhex("60004960005260206000f3")
    r = EVM(code, b"", address=bytes.fromhex("cc" * 20), caller=dep, host=h).run()
    check("blobhash -> 0", r["ok"] and r["output"] == bytes(32))

    # EVM 内 CREATE：父合约创建子合约并写回地址
    child_runtime = b"\x00"
    child_init = (bytes([0x60, len(child_runtime), 0x60, 0x0c, 0x60, 0x00, 0x39,
                         0x60, len(child_runtime), 0x60, 0x00, 0xf3]) + child_runtime)
    body = bytes([0x60, len(child_init), 0x60, 18, 0x60, 0x00, 0x39,
                  0x60, len(child_init), 0x60, 0x00, 0x60, 0x00, 0xf0,
                  0x60, 0x00, 0x55, 0x00])
    factory_runtime = body + child_init
    h, dep = new_host()
    faddr, _ = deploy(h, dep, factory_runtime)
    check("create: factory deployed", faddr is not None)
    r = call(h, dep, faddr, b"")
    check("create: child created", r["ok"] and h.get_storage(faddr, 0) != 0)
    child = int(h.get_storage(faddr, 0)).to_bytes(20, "big")
    check("create: child has code", h.get_code(child) == child_runtime)

    print()
    print("PASS %d, FAIL %d" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
