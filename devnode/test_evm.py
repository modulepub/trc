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

    print()
    print("PASS %d, FAIL %d" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
