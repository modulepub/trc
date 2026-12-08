"""GC 合约端到端自检（进程内跑 TRC devnode 的 EVM 与合约）。

用法：
    python contracts/test_gc.py          # 依次跑 p1 p2 p3 p4（各自独立链）
    python contracts/test_gc.py p1       # 只跑一个阶段
断言全部落在账本口径上：库存、GC股本、GC分润、仓位数、订单状态、合约 USDT 余额。
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.environ.setdefault("TRC_DATA_DIR", tempfile.mkdtemp(prefix="trc-gc-"))
sys.path.insert(0, os.path.join(ROOT, "devnode"))
sys.path.insert(0, HERE)

import abi  # noqa: E402
import server  # noqa: E402
from evm import EVM  # noqa: E402
from trc_sig import new_key  # noqa: E402

NODE = server.NODE
ONE = 10 ** 6
TOTAL = 200_000_000 * ONE
UNIT_TRC = 10 ** 18
FEE = 60000 * server.COEFFICIENT // 10 ** 12
YEAR = 365 * 86_400

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name, detail)


def revert_reason(r):
    """从 revert 数据里解出 Error(string)；没有就退回 'revert'。"""
    out = r.get("output") or b""
    if len(out) >= 68 and out[:4] == bytes.fromhex("08c379a0"):
        n = int.from_bytes(out[36:68], "big")
        return out[68:68 + n].decode("utf-8", "replace")
    return r.get("error", "")


class Chain:
    def __init__(self):
        self.n = NODE
        self.arts = {}

    def art(self, name):
        if name not in self.arts:
            self.arts[name] = json.load(open(os.path.join(HERE, "build", name + ".json"),
                                             encoding="utf-8"))
        return self.arts[name]

    def fund(self, addr, trc=1_000_000):
        bal, non = self.n.accounts.get(addr, [0, 0])
        self.n.accounts[addr] = [bal + trc * UNIT_TRC, non]

    def _run(self, frm, to, data):
        nonce = self.n.accounts.get(frm, [0, 0])[1]
        t = {"from": frm.hex(), "to": to.hex() if to else "", "nonce": nonce,
             "amount": 0, "gas_limit": server.CONTRACT_GAS,
             "gas_price": server.COEFFICIENT, "data": data.hex(), "txid": "00" * 32}
        r = self.n.exec_contract(t, self.n.block_time(), len(self.n.blocks))
        bal, _ = self.n.accounts.get(frm, [0, 0])
        self.n.accounts[frm] = [bal - int(r["gas_used"]) * server.COEFFICIENT, nonce + 1]
        return r

    def deploy(self, frm, name, types=(), values=()):
        art = self.art(name)
        data = bytes.fromhex(art["bytecode"][2:]) + abi.encode(list(types), list(values))
        nonce = self.n.accounts.get(frm, [0, 0])[1]
        to = self.n.contract_address(frm, nonce)
        r = self._run(frm, to, data)
        if not r["ok"]:
            raise RuntimeError("deploy %s: %s" % (name, revert_reason(r)))
        return to

    def call(self, frm, to, sig, types=(), values=(), out=()):
        r = self._run(frm, to, abi.call_data(sig, types, values))
        if not r["ok"]:
            raise RuntimeError("%s: %s" % (sig, revert_reason(r)))
        return abi.decode(list(out), r["output"]) if out else []

    def try_call(self, frm, to, sig, types=(), values=()):
        r = self._run(frm, to, abi.call_data(sig, types, values))
        return r["ok"], revert_reason(r)

    def read(self, to, sig, types=(), values=(), out=("uint256",)):
        host = self.n._new_host(self.n.block_time(), len(self.n.blocks))
        ev = EVM(None, abi.call_data(sig, types, values), address=to,
                 caller=b"\0" * 20, host=host)
        r = ev.run()
        if not r["ok"]:
            raise RuntimeError("read %s: %s" % (sig, revert_reason(r)))
        return abi.decode(list(out), r["output"])

    def advance(self, seconds):
        self.n.clock_offset += int(seconds)
        self.n.last_time = max(int(self.n.last_time), self.n.block_time())

    def usdt_of(self, addr):
        return self.read(self.usdt, "balanceOf(address)", ["address"], [addr])[0]

    def gc_of(self, addr):
        return self.read(self.gc, "balanceOf(address)", ["address"], [addr])[0]

    def approve(self, user, amount):
        self.call(user, self.usdt, "approve(address,uint256)", ["address", "uint256"],
                  [self.ex, amount])

    def approve_gc(self, user, amount):
        self.call(user, self.gc, "approve(address,uint256)", ["address", "uint256"],
                  [self.ex, amount])

    def mint(self, user, amount):
        self.call(NODE.addr, self.usdt, "mint(address,uint256)", ["address", "uint256"],
                  [user, amount])

    def order(self, oid=1):
        return self.read(self.ex, "sellOrders(uint256)", ["uint256"], [oid],
                         out=("address", "uint256", "uint256", "uint256",
                              "bool", "bool", "bool"))

    def position(self, pid=1):
        return self.read(self.ex, "positions(uint256)", ["uint256"], [pid],
                         out=("address", "uint256", "uint256", "uint256", "uint256",
                              "bool", "bool", "uint256", "uint256", "uint256"))

    def request(self, pid=1):
        return self.read(self.ex, "withdrawRequests(uint256)", ["uint256"], [pid],
                         out=("address", "uint256", "uint256", "uint256", "uint256",
                              "bool", "bool"))

    def borrow(self, amount):
        """服务公司申请借用，等满 7 天再执行。"""
        self.call(NODE.addr, self.ex, "requestEquityWithdraw(uint256)", ["uint256"], [amount])
        self.advance(7 * 86_400 + 1)
        self.call(NODE.addr, self.ex, "executeEquityWithdraw(uint256)", ["uint256"], [1])


def setup(c):
    dep = NODE.addr
    c.gc = c.deploy(dep, "GCShare", ["uint256"], [TOTAL])
    c.usdt = c.deploy(dep, "GCUSDT")
    c.ex = c.deploy(dep, "GCExchange", ["address", "address", "address"], [c.gc, c.usdt, dep])
    c.cat = c.deploy(dep, "GCProjectCatalog",
                     ["address", "address", "address", "string", "string"],
                     [c.ex, dep, c.gc, "GC 服务公司", "GC 担保公司"])
    c.doc = c.deploy(dep, "GCDocument", ["address"], [c.ex])
    c.led = c.deploy(dep, "GCLedger", ["address", "address"], [c.ex, c.gc])
    c.call(dep, c.gc, "transfer(address,uint256)", ["address", "uint256"], [c.ex, TOTAL])
    c.call(dep, c.usdt, "setExchange(address)", ["address"], [c.ex])
    return dep


def users(c, n=4):
    out = []
    for _ in range(n):
        priv, addr, pub = new_key()
        c.fund(addr)
        c.mint(addr, 10_000 * ONE)
        out.append(addr)
    return out


# ---------------------------------------------------------------- P1
def p1(c, dep, u1, u2, u3):
    print("\n--- P1 资产与分润 ---")
    check("PG1 部署与授权", c.read(c.ex, "inventory()")[0] == TOTAL and c.gc_of(c.ex) == TOTAL)
    name = c.read(c.gc, "name()", out=("string",))[0]
    sym = c.read(c.gc, "symbol()", out=("string",))[0]
    dec = c.read(c.gc, "decimals()")[0]
    check("PG2 币名=GC份额 / symbol=GC / 6 位",
          name == "GC份额" and sym == "GC" and dec == 6, (name, sym, dec))

    c.approve(u1, 1_000 * ONE)
    c.call(u1, c.ex, "deposit(uint256)", ["uint256"], [1_000 * ONE])
    c.approve(u2, 2_000 * ONE)
    c.call(u2, c.ex, "deposit(uint256)", ["uint256"], [2_000 * ONE])
    check("P1 兑入后 GC 余额", c.gc_of(u1) == 1_000 * ONE)
    check("P1 兑入后 GC股本", c.read(c.ex, "gcEquity()")[0] == 3_000 * ONE)
    check("P1 兑入后库存", c.read(c.ex, "inventory()")[0] == TOTAL - 3_000 * ONE)

    c.borrow(2_500 * ONE)
    check("P1 借用后 GC股本", c.read(c.ex, "gcEquity()")[0] == 500 * ONE)
    check("P1 借用后缺口", c.read(c.ex, "equityGap()")[0] == 2_500 * ONE)
    check("P1 可质押量", c.read(c.ex, "stakeCapacity()")[0] == 2_500 * ONE)

    t1 = c.n.block_time()
    c.approve_gc(u1, 100 * ONE)
    c.call(u1, c.ex, "stake(uint256,uint256,uint256)", ["uint256", "uint256", "uint256"],
           [100 * ONE, t1 + 86_400, 0])
    pos = c.position(1)
    check("P1 质押仓位", pos[0].lower() == "0x" + u1.hex() and pos[1] == 100 * ONE and pos[5])

    c.advance(3_600)
    eq0 = c.read(c.ex, "gcEquity()")[0]
    c.approve(dep, 900 * ONE)
    c.call(dep, c.ex, "contribute(uint256,uint256,uint256,uint256)",
           ["uint256", "uint256", "uint256", "uint256"],
           [900 * ONE, t1, t1 + 3_600, 0])
    eq1 = c.read(c.ex, "gcEquity()")[0]
    profit = c.read(c.ex, "gcProfitOf(address)", ["address"], [u1])[0]
    check("P1 contribute 的 1/3 进 GC股本", eq1 - eq0 == 300 * ONE, eq1 - eq0)
    check("P1 contribute 的 2/3 进 GC分润", profit == 600 * ONE, profit)
    check("P1 GC分润池 = 可领取合计", c.read(c.ex, "gcProfit()")[0] == profit)

    before = c.usdt_of(u1)
    c.call(u1, c.ex, "claim()")
    check("P1 领取到账", c.usdt_of(u1) - before == profit)
    check("P1 领取后 GC分润池归零", c.read(c.ex, "gcProfit()")[0] == 0)

    c.approve_gc(u1, 900 * ONE)
    c.call(u1, c.ex, "redeem(uint256)", ["uint256"], [900 * ONE])
    o = c.order(1)
    check("P1 兑出不足整笔 → 公价卖单", o[0].lower() == "0x" + u1.hex()
          and o[1] == 900 * ONE and o[4] is True, o)
    check("P1 挂单不支付 USDT", c.gc_of(u1) == 0)

    c.approve_gc(u2, 10_000)
    ok, err = c.try_call(u2, c.ex, "placePublicSell(uint256)", ["uint256"], [10_000])
    check("P1 尘埃单被拒", not ok and "手续费" in err, err)

    pool = c.read(c.ex, "gcEquity()")[0]
    before = c.usdt_of(u1)
    c.call(u2, c.ex, "settlePublicOrders()")
    o2 = c.order(1)
    check("P1 部分兑付后卖单仍活动", o2[4] is True and o2[1] == 900 * ONE - pool, (pool, o2))
    check("P1 卖家到账 = 兑付额 − 手续费", c.usdt_of(u1) - before == pool - FEE,
          (c.usdt_of(u1) - before, pool, FEE))
    check("P1 GC股本清零", c.read(c.ex, "gcEquity()")[0] == 0)

    c.approve(u3, 1_000 * ONE)
    c.call(u3, c.ex, "donateToEquity(uint256,string)", ["uint256", "string"],
           [1_000 * ONE, "补池"])
    o3 = c.order(1)
    check("P1 剩余卖单兑完", o3[4] is False and o3[1] == 0, o3)
    check("P1 GC股本余量", c.read(c.ex, "gcEquity()")[0] == 1_000 * ONE - (900 * ONE - pool))

    equity = c.read(c.ex, "gcEquity()")[0]
    profit_pool = c.read(c.ex, "gcProfit()")[0]
    guarantee = c.read(c.ex, "guaranteePrice(address)", ["address"], [dep])[0]
    check("P1 合约 USDT = GC股本 + GC分润 + 担保价",
          c.usdt_of(c.ex) == equity + profit_pool + guarantee,
          (c.usdt_of(c.ex), equity, profit_pool, guarantee))
    check("P1 库存 + 对外债权 = 总供应",
          c.read(c.ex, "inventory()")[0] + c.read(c.ex, "outstandingGcc()")[0] == TOTAL)


# ---------------------------------------------------------------- P2
def p2(c, dep, u1, u2, u3):
    print("\n--- P2 担保、股本借用投票 ---")
    c.approve(u1, 10_000 * ONE)
    c.call(u1, c.ex, "deposit(uint256)", ["uint256"], [10_000 * ONE])
    c.approve(u2, 10_000 * ONE)
    c.call(u2, c.ex, "deposit(uint256)", ["uint256"], [10_000 * ONE])
    c.mint(u2, 5_000 * ONE)
    c.borrow(15_000 * ONE)

    t = c.n.block_time()
    far = t + 3 * YEAR
    c.approve_gc(u1, 1_000 * ONE)
    c.call(u1, c.ex, "stake(uint256,uint256,uint256)", ["uint256", "uint256", "uint256"],
           [1_000 * ONE, far, 0])
    c.approve_gc(u2, 500 * ONE)
    c.call(u2, c.ex, "stake(uint256,uint256,uint256)", ["uint256", "uint256", "uint256"],
           [500 * ONE, far, 0])
    check("P2 两笔质押", c.position(1)[1] == 1_000 * ONE and c.position(2)[1] == 500 * ONE)
    c.approve(dep, 2_000 * ONE)

    # 新担保人：须有一笔质押连续满 1 年
    c.approve(u2, 2_000 * ONE)
    ok, err = c.try_call(u2, c.ex, "bidGuarantee(uint256)", ["uint256"], [2_000 * ONE])
    check("P2 未满一年不能成为担保人", not ok and "stake year" in err, err)

    c.advance(YEAR + 86_400)
    c.call(u2, c.ex, "bidGuarantee(uint256)", ["uint256"], [2_000 * ONE])
    check("P2 担保人身份", c.read(c.ex, "isGuarantor(address)", ["address"], [u2],
                                  out=("bool",))[0] is True)
    check("P2 担保价", c.read(c.ex, "guaranteePrice(address)", ["address"], [u2])[0] == 2_000 * ONE)
    check("P2 担保人名单", c.read(c.ex, "guarantorList(uint256)", ["uint256"], [1],
                                  out=("address",))[0].lower() == "0x" + u2.hex())
    p2pos = c.position(2)
    check("P2 担保仓位锁死", p2pos[6] is True and p2pos[3] == 2 ** 256 - 1)
    check("P2 担保时段系数起点", p2pos[7] > 0)

    # 系数 2：同一小时里 u2 的 500 枚按 1000 枚计时
    t_bid = c.n.block_time()
    c.approve(dep, 1_800 * ONE)
    c.call(dep, c.ex, "contribute(uint256,uint256,uint256,uint256)",
           ["uint256", "uint256", "uint256", "uint256"],
           [900 * ONE, t_bid - 3_600, t_bid, 0])
    p_u1 = c.read(c.ex, "gcProfitOf(address)", ["address"], [u1])[0]
    p_u2 = c.read(c.ex, "gcProfitOf(address)", ["address"], [u2])[0]
    check("P2 担保前时段系数为 1", p_u1 > p_u2, (p_u1, p_u2))

    c.advance(3_600)
    c.call(dep, c.ex, "contribute(uint256,uint256,uint256,uint256)",
           ["uint256", "uint256", "uint256", "uint256"],
           [900 * ONE, t_bid, t_bid + 3_600, 0])
    q_u1 = c.read(c.ex, "gcProfitOf(address)", ["address"], [u1])[0] - p_u1
    q_u2 = c.read(c.ex, "gcProfitOf(address)", ["address"], [u2])[0] - p_u2
    check("P2 系数 2：500 枚按 1000 枚计", abs(q_u1 - q_u2) <= 1, (q_u1, q_u2))

    # 借用投票：申请时快照有资格地址
    c.call(dep, c.ex, "requestEquityWithdraw(uint256)", ["uint256"], [1_000 * ONE])
    req = c.read(c.ex, "withdrawRequestSeq()")[0]
    check("P2 借用申请", c.request(req)[1] == 1_000 * ONE)
    c.call(u1, c.ex, "voteEquityWithdraw(uint256,bool)", ["uint256", "bool"], [req, True])
    c.call(u2, c.ex, "voteEquityWithdraw(uint256,bool)", ["uint256", "bool"], [req, True])
    check("P2 票数够即拨付", c.request(req)[5] is True)

    # 否决：一票反对即定局
    c.call(dep, c.ex, "requestEquityWithdraw(uint256)", ["uint256"], [500 * ONE])
    req2 = c.read(c.ex, "withdrawRequestSeq()")[0]
    c.call(u1, c.ex, "voteEquityWithdraw(uint256,bool)", ["uint256", "bool"], [req2, False])
    check("P2 反对即关闭", c.request(req2)[6] is True and c.request(req2)[5] is False)

    check("P2 合约 USDT = GC股本 + GC分润 + 担保价",
          c.usdt_of(c.ex) == c.read(c.ex, "gcEquity()")[0]
          + c.read(c.ex, "gcProfit()")[0]
          + c.read(c.ex, "guaranteePrice(address)", ["address"], [u2])[0])


# ---------------------------------------------------------------- P3
def p3(c, dep, u1, u2, u3):
    print("\n--- P3 破产清算 ---")
    c.approve(u1, 10_000 * ONE)
    c.call(u1, c.ex, "deposit(uint256)", ["uint256"], [10_000 * ONE])
    c.approve(u2, 5_000 * ONE)
    c.call(u2, c.ex, "deposit(uint256)", ["uint256"], [5_000 * ONE])
    c.borrow(10_000 * ONE)

    t = c.n.block_time()
    c.approve_gc(u2, 1_000 * ONE)
    c.call(u2, c.ex, "stake(uint256,uint256,uint256)", ["uint256", "uint256", "uint256"],
           [1_000 * ONE, t + 3 * YEAR, 0])
    c.advance(YEAR + 86_400)
    c.approve(u2, 3_000 * ONE)
    c.call(u2, c.ex, "bidGuarantee(uint256)", ["uint256"], [3_000 * ONE])
    check("P3 担保金入池", c.read(c.ex, "guaranteePrice(address)", ["address"], [u2])[0] == 3_000 * ONE)

    # 挂出比股本更大的公价卖单 → 兑不完
    c.approve_gc(u1, 8_000 * ONE)
    c.call(u1, c.ex, "placePublicSell(uint256)", ["uint256"], [8_000 * ONE])
    c.advance(YEAR + 86_400)
    check("P3 存在满一年的公价卖单",
          c.read(c.ex, "hasStalePublicOrder()", out=("bool",))[0] is True)

    ok, err = c.try_call(u1, c.ex, "proposeBankruptcy()")
    check("P3 非质押人不能发起破产", not ok and "stake" in err, err)
    c.call(u2, c.ex, "proposeBankruptcy()")
    c.call(u2, c.ex, "voteBankruptcy(bool)", ["bool"], [True])
    c.advance(7 * 86_400 + 1)
    c.call(u1, c.ex, "closeBankruptcy()")
    check("P3 已进入破产", c.read(c.ex, "bankrupt()", out=("bool",))[0] is True)
    check("P3 担保价并入 GC股本", c.read(c.ex, "guaranteePrice(address)", ["address"], [u2])[0] == 0)
    o = c.order(1)
    check("P3 公价卖单已兑完", o[4] is False and o[1] == 0, o)
    check("P3 GC股本清零", c.read(c.ex, "gcEquity()")[0] == 0)

    c.call(u2, c.ex, "releaseGuarantor()")
    check("P3 担保身份解除",
          c.read(c.ex, "isGuarantor(address)", ["address"], [u2], out=("bool",))[0] is False)


# ---------------------------------------------------------------- P4
def p4(c, dep, u1, u2, u3):
    print("\n--- P4 创业成功、终止服务公司、积分 ---")
    c.approve(u1, 10_000 * ONE)
    c.call(u1, c.ex, "deposit(uint256)", ["uint256"], [10_000 * ONE])
    c.approve(u2, 1_000 * ONE)
    c.call(u2, c.ex, "deposit(uint256)", ["uint256"], [1_000 * ONE])
    c.borrow(10_000 * ONE)

    t = c.n.block_time()
    c.approve_gc(u2, 1_000 * ONE)
    c.call(u2, c.ex, "stake(uint256,uint256,uint256)", ["uint256", "uint256", "uint256"],
           [1_000 * ONE, t + 3 * YEAR, 0])
    c.advance(YEAR + 86_400)
    c.approve(u2, 5_000 * ONE)
    c.call(u2, c.ex, "bidGuarantee(uint256)", ["uint256"], [5_000 * ONE])

    c.mint(u3, 200_000_000 * ONE)
    c.approve(u3, 200_000_000 * ONE)
    c.call(u3, c.ex, "donateToEquity(uint256,string)", ["uint256", "string"],
           [200_000_000 * ONE, "创业"])
    check("P4 GC股本丰盈", c.read(c.ex, "gcEquity()")[0] >= 200_000_000 * ONE)

    c.call(u2, c.ex, "proposeVenture()")
    c.call(u2, c.ex, "voteVenture(bool)", ["bool"], [True])
    c.advance(7 * 86_400 + 1)
    equity_before = c.read(c.ex, "gcEquity()")[0]
    c.call(u1, c.ex, "closeVenture()")
    check("P4 创业成功", c.read(c.ex, "ventureDone()", out=("bool",))[0] is True)
    check("P4 GC股本清零", c.read(c.ex, "gcEquity()")[0] == 0)
    check("P4 担保清退并退款",
          c.read(c.ex, "isGuarantor(address)", ["address"], [u2], out=("bool",))[0] is False
          and c.read(c.ex, "guaranteePrice(address)", ["address"], [u2])[0] == 0)

    # 按冻结持有量领取赠送
    h1 = c.gc_of(u1)
    before = c.usdt_of(u1)
    c.call(u1, c.ex, "claimVentureGift()")
    got1 = c.usdt_of(u1) - before
    before2 = c.usdt_of(u2)
    c.call(u2, c.ex, "claimVentureGift()")
    got2 = c.usdt_of(u2) - before2
    check("P4 赠送按持有量", got1 > 0 and got2 > 0 and got1 > got2, (got1, got2))
    check("P4 赠送总额不超过 GC股本", got1 + got2 <= equity_before, (got1, got2, equity_before))

    # 积分：创业成功后才能记
    c.call(dep, c.led, "postProfit(address,uint256,bool)", ["address", "uint256", "bool"],
           [u1, 800 * ONE, True])
    pts = c.read(c.led, "pointsOf(address)", ["address"], [u1])[0]
    check("P4 积分按金价折算", pts == 800 * ONE * ONE // (80 * ONE), pts)
    c.call(u1, c.led, "transferPoints(address,uint256)", ["address", "uint256"], [u2, pts // 2])
    check("P4 积分可转账", c.read(c.led, "pointsOf(address)", ["address"], [u2])[0] == pts // 2)

    # 终止服务公司：必须先创业成功
    c.call(u2, c.ex, "proposeTerminateProxy(address)", ["address"], [dep])
    c.call(u2, c.ex, "voteTerminateProxy(bool)", ["bool"], [True])
    c.advance(7 * 86_400 + 1)
    c.call(u2, c.ex, "closeTerminateProxy()")
    check("P4 服务公司地址清空", c.read(c.ex, "proxy()", out=("address",))[0] == "0x" + "00" * 20)


PHASES = {"p1": p1, "p2": p2, "p3": p3, "p4": p4}


def main():
    phase = sys.argv[1] if len(sys.argv) > 1 else "all"
    if phase == "all":
        rc = 0
        for ph in PHASES:
            env = dict(os.environ)
            env["TRC_DATA_DIR"] = tempfile.mkdtemp(prefix="trc-gc-" + ph + "-")
            env["PYTHONIOENCODING"] = "utf-8"
            print("\n" + "=" * 24, ph, "=" * 24)
            rc |= subprocess.run([sys.executable, os.path.abspath(__file__), ph],
                                 env=env).returncode
        return rc

    c = Chain()
    dep = setup(c)
    print("chain dir", DATA, "phase", phase)
    u1, u2, u3, u4 = users(c)
    PHASES[phase](c, dep, u1, u2, u3)
    print("\nPASS %d, FAIL %d" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
