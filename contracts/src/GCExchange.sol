// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "./GCShare.sol";
import "./GCUSDT.sol";

/// @dev MVP：兑入兑出、缺口质押、contribute 瀑布、股本借用；完整规则见执行.md
contract GCExchange {
    GCShare public gcShare;
    GCUSDT public usdt;

    uint256 internal constant TOTAL_SUPPLY = 200_000_000 * 1e6;
    uint256 internal constant ONE = 1e6; // 1 GC份额 / 1 USDT 最小单位

    address internal founder;
    address public proxy;
    bool public ventureDone;
    bool public bankrupt;
    uint256 internal ventureClearedAt;

    /// @dev 单笔质押的最小数量：1 GC份额。有一笔在押且解锁期晚于投票截至，即有一票
    uint256 internal constant MIN_STAKE = ONE;
    uint256 internal constant TOTAL_EQUITY_CAPITAL = 200_000_000 * ONE;
    uint256 internal constant VOTE_PERIOD = 7 days;
    /// @dev 公价卖单挂出后，GC股本未兑付满此时长才可发起破产
    uint256 internal constant PUBLIC_ORDER_UNPAID = 365 days;
    /// @dev 系统兑付一笔挂单时，按这么多 gas 估算费用。费用 = 该值 × gasprice / 1e12，单位是 USDT 最小单位。新挂单的 USDT 必须多于这笔费用；gasprice 为 0 或费用更低时，最低仍是这个数。
    uint256 internal constant SETTLEMENT_GAS = 60000;
    /// @dev 新担保人准入：须有一笔质押从锁定起连续满此时长且仍在押
    uint256 internal constant GUARANTOR_STAKE_PERIOD = 365 days;

    uint256 public inventory;
    uint256 public totalStaked;
    /// @dev GC股本：兑付与借还的总账，恒 ≥ 0
    uint256 public gcEquity;
    /// @dev GC分润：已记入各地址、尚未领取的 USDT 合计。与 gcProfitOf 之和恒等
    uint256 public gcProfit;
    uint256 public quote; // USDT 最小单位 / 1 GC份额 最小单位
    uint256 public totalHistoricalDividends;
    uint256 internal ventureGiftUsdt;
    uint256 internal ventureGiftSupply;
    uint256 internal ventureGiftPaid;
    uint32 internal ventureSnapId;
    mapping(address => uint256) internal ventureHoldingExtra;
    mapping(address => bool) internal ventureExtraSeen;
    mapping(address => bool) internal ventureGiftClaimed;

    uint256 public orderIdSeq;
    uint256 public buyIdSeq;
    uint256 public positionIdSeq;
    uint256 public withdrawRequestSeq;
    uint256 public localBorrowSeq;
    uint256 internal nativeLineIdSeq;
    uint256 internal constant NATIVE_MARK_BATCH_MAX = 80;

    struct NativeLine {
        uint256 nativeDividendId;
        address user;
        bool paid;
    }

    mapping(uint256 => NativeLine) internal nativeLines;
    mapping(uint256 => mapping(address => bool)) internal nativeDividendPaid;

    struct SellOrder {
        address seller;
        uint256 amount;
        uint256 price;
        uint256 createdAt;
        bool active;
        bool isPublic;
        bool allowPartial;
    }

    struct BuyOrder {
        address buyer;
        uint256 amount;
        uint256 usdtLocked;
        uint256 price;
        uint256 createdAt;
        bool active;
        bool isPublic;
        bool allowPartial;
    }

    struct StakePosition {
        address owner;
        uint256 amount;
        uint256 lockStart;
        uint256 unlockTime;
        uint256 unstakeAt;
        bool active;
        bool guarantorLock;
        /// @dev 该仓位开始按系数 2 计时的时刻。0 表示还没有大于 0 的担保价
        uint256 guarantorSince;
        /// @dev 系数 2 结束的时刻。0 表示尚未结束，计到当前
        uint256 guarantorUntil;
        /// @dev 定向投资的项目编号。0 表示不选项目
        uint256 projectId;
    }

    struct EquityWithdrawRequest {
        address requester;
        uint256 amount;
        uint256 deadline;
        uint256 yesVotes;
        uint256 noVotes;
        bool executed;
        bool closed;
    }

    /// @dev 本土货币结算的特殊借出：账上已经转入且已经领取完成，没有真实 USDT。
    struct LocalSettlementBorrow {
        uint256 amount;
        bool claimed;
    }

    struct BankruptcyVote {
        address proposer;
        uint256 deadline;
        uint256 yesVotes;
        uint256 noVotes;
        bool open;
    }

    mapping(uint256 => SellOrder) public sellOrders;
    mapping(uint256 => BuyOrder) public buyOrders;
    mapping(uint256 => StakePosition) public positions;
    mapping(uint256 => EquityWithdrawRequest) public withdrawRequests;
    mapping(uint256 => LocalSettlementBorrow) public localBorrows;
    mapping(uint256 => mapping(address => bool)) internal withdrawVoted;
    mapping(uint256 => uint256) internal withdrawEligibleCount;
    mapping(uint256 => mapping(address => bool)) public withdrawEligible;
    BankruptcyVote public bankruptcyVote;
    uint256 public bankruptcyEpoch;
    uint256 public bankruptcyClosedAt;
    mapping(uint256 => mapping(address => bool)) internal bankruptcyVoted;
    mapping(address => uint256) public stakedByAddress;
    mapping(address => uint256) public openSellGcc;
    mapping(address => uint256) public gcProfitOf;
    mapping(address => uint256) public guaranteePrice;
    mapping(address => bool) public isGuarantor;
    address[] public guarantorList;

    struct VentureVote {
        address proposer;
        uint256 deadline;
        uint256 yesVotes;
        uint256 noVotes;
        bool open;
    }

    VentureVote public ventureVote;
    uint256 public ventureEpoch;
    uint256 public ventureClosedAt;
    mapping(uint256 => mapping(address => bool)) internal ventureVoted;

    struct TerminateProxyVote {
        address proposer;
        address target;
        uint256 deadline;
        uint256 yesVotes;
        uint256 noVotes;
        bool open;
    }

    TerminateProxyVote public terminateProxyVote;
    uint256 public terminateProxyEpoch;
    uint256 internal terminateProxyClosedAt;
    mapping(uint256 => mapping(address => bool)) internal terminateProxyVoted;

    /// @notice GC股本捐赠账单（升级新增，占用 __gap 中的一个槽位）
    struct Donation {
        address donor;
        uint256 amount;
        uint256 at;
        string note;
    }

    uint256 public donationSeq;
    mapping(uint256 => Donation) internal donations;

    uint256[46] private __gap;

    event Deposited(address indexed user, uint256 amount, uint256 usdtPaid);
    event Donated(uint256 indexed id, address indexed donor, uint256 amount, string note);
    event Redeemed(address indexed user, uint256 amount, uint256 usdtPaid);
    event RedeemQueuedAsOrder(address indexed user, uint256 orderId, uint256 amount);
    event BuyCancelled(address indexed buyer, uint256 indexed orderId, uint256 usdtRefund);
    event OrderFilled(
        address indexed seller,
        address indexed buyer,
        uint256 sellId,
        uint256 buyId,
                uint256 amount,
        uint256 usdtAmount
    );
    event Staked(address indexed user, uint256 positionId, uint256 amount, uint256 unlockTime, uint256 projectId);
    event EquityWithdrawVoted(uint256 indexed requestId, address indexed voter, bool yes);
    event Unstaked(address indexed user, uint256 positionId, uint256 amount);
    event Contributed(uint256 amount, uint256 toGcEquity, uint256 toGcProfit, uint256 projectId);
    event LocalSettlement(uint256 indexed requestId, uint256 amount, uint256 toGcEquity);
    event EquityWithdrawExecuted(uint256 requestId, uint256 amount, address to);
    event BankruptcyProposed(address indexed proposer, uint256 deadline);
    event BankruptcyVoted(address indexed voter, bool yes);
    event BankruptcyVoteTerminated();
    event BankruptcySettled(uint256 mergedGuarantee, uint256 quoteAtSettle, uint256 gcRedeemed);
    event VentureProposed(address indexed proposer, uint256 deadline);
    event VentureVoted(address indexed voter, bool yes);
    event VentureCleared(uint256 refunded, uint256 giftUsdt, uint256 giftSupply);
    event VentureGiftClaimed(address indexed user, uint256 holding, uint256 usdtAmount);
    event GuarantorReleased(address indexed guarantor);
    event TerminateProxyProposed(address indexed proposer, address indexed target, uint256 deadline);
    event TerminateProxyVoted(address indexed voter, bool yes);
    event ProxyTerminated(address indexed proxy);
    event NativeDividendPaid(uint256 indexed lineId, uint256 nativeDividendId, address indexed user);
    event NativeDividendBatchPaid(uint256 count);

    modifier onlyProxy() {
        require(msg.sender == proxy, "proxy");
        _;
    }

    /// @dev TRC 不提供代理升级（白皮书 §4.6）：部署即定稿，构造时一次写完初值。
    constructor(address gc_, address usdt_, address founder_) {
        require(gc_ != address(0) && usdt_ != address(0) && founder_ != address(0), "zero");
        gcShare = GCShare(gc_);
        usdt = GCUSDT(usdt_);
        founder = founder_;
        proxy = founder_;
        guarantorList.push(founder_);
        isGuarantor[founder_] = true;
        quote = ONE;
        inventory = TOTAL_SUPPLY;
    }

    /// @dev 服务公司地址在部署时确定，之后不能改成另一个地址
    function setProxy(address) external pure {
        revert("fixed");
    }

    function outstandingGcc() public view returns (uint256) {
        return TOTAL_SUPPLY - inventory;
    }

    /// @dev 缺口按面值比较：1 个 GC份额 最小单位对应 1 个 USDT 最小单位，不再乘 ONE
    function equityGap() public view returns (uint256) {
        uint256 debt = outstandingGcc();
        if (gcEquity >= debt) return 0;
        return debt - gcEquity;
    }

    function stakeCapacity() public view returns (uint256) {
        uint256 gap = equityGap();
        if (totalStaked >= gap) return 0;
        return gap - totalStaked;
    }

    function _maybeRaiseQuote() internal {
        uint256 out = outstandingGcc();
        if (out == 0) return;
        uint256 backing = (gcEquity * ONE) / out;
        if (backing > quote) quote = backing;
    }

    function deposit(uint256 amount) external {
        require(amount > 0, "amount");
        require(inventory >= amount, "inventory");
        uint256 usdtCost = (amount * quote) / ONE;
        require(usdt.transferFrom(msg.sender, address(this), usdtCost), "usdt");
        inventory -= amount;
        require(gcShare.transfer(msg.sender, amount), "gc");
        gcEquity += usdtCost;
        emit Deposited(msg.sender, amount, usdtCost);
    }

    /// @dev 用户把 USDT 直接转进本合约时由代币回调。按公价转出 GC份额：数量 = 收到的 USDT × ONE / 公价。
    function onUsdtReceived(address from, uint256 usdtAmount) external {
        require(msg.sender == address(usdt), "usdt");
        require(from != address(0) && from != address(this), "from");
        require(usdtAmount > 0, "amount");
        uint256 gcOut = (usdtAmount * ONE) / quote;
        require(gcOut > 0, "price");
        require(inventory >= gcOut, "inventory");
        inventory -= gcOut;
        gcEquity += usdtAmount;
        require(gcShare.transfer(from, gcOut), "gc");
        emit Deposited(from, gcOut, usdtAmount);
    }

    /// @dev 兑出。GC股本够付整笔就立即支付，不扣 gas 费。不够则整笔挂成公价卖单，不回滚。
    function redeem(uint256 amount) external {
        require(amount > 0, "amount");
        uint256 pay = (amount * quote) / ONE;
        require(pay > 0, "price");
        require(gcShare.transferFrom(msg.sender, address(this), amount), "gc");
        if (gcEquity >= pay) {
            gcEquity -= pay;
            inventory += amount;
            require(usdt.transfer(msg.sender, pay), "usdt");
            emit Redeemed(msg.sender, amount, pay);
            return;
        }
        uint256 id = _enqueuePublicSell(msg.sender, amount);
        emit RedeemQueuedAsOrder(msg.sender, id, amount);
    }

    /// @dev 公价卖出挂单。锁进 GC份额，不在这一笔里兑付。GC股本不够也可以挂。
    function placePublicSell(uint256 amount) external {
        require(amount > 0, "amount");
        require(quote > 0, "price");
        require(gcShare.transferFrom(msg.sender, address(this), amount), "gc");
        uint256 id = _enqueuePublicSell(msg.sender, amount);
        emit RedeemQueuedAsOrder(msg.sender, id, amount);
    }

    /// @dev 公价买入。库存够整笔就当场成交。不够则整笔改成挂单，锁定 USDT，稍后由系统从库存兑付。
    function placePublicBuy(uint256 amount) external {
        require(amount > 0, "amount");
        uint256 cost = (amount * quote) / ONE;
        require(cost > 0, "cost");
        require(usdt.transferFrom(msg.sender, address(this), cost), "usdt");
        if (inventory >= amount) {
            inventory -= amount;
            gcEquity += cost;
            require(gcShare.transfer(msg.sender, amount), "gc");
            emit Deposited(msg.sender, amount, cost);
            return;
        }
        _enqueueBuy(msg.sender, amount, cost, quote, true, true);
    }

    function cancelBuy(uint256 id) external {
        BuyOrder storage b = buyOrders[id];
        require(b.active, "inactive");
        require(b.buyer == msg.sender, "owner");
        b.active = false;
        uint256 refund = b.usdtLocked;
        b.usdtLocked = 0;
        if (refund > 0) require(usdt.transfer(msg.sender, refund), "usdt");
        emit BuyCancelled(msg.sender, id, refund);
    }

    function cancelOrder(uint256 id) external {
        SellOrder storage o = sellOrders[id];
        require(o.active, "inactive");
        require(o.seller == msg.sender, "owner");
        if (o.isPublic) require(!bankrupt, "bankrupt");
        o.active = false;
        openSellGcc[msg.sender] -= o.amount;
        require(gcShare.transfer(msg.sender, o.amount), "gc");
    }

    function stake(uint256 amount, uint256 unlockTime, uint256 projectId) external {
        require(amount >= MIN_STAKE, "min");
        require(unlockTime > block.timestamp, "unlock");
        require(amount <= stakeCapacity(), "capacity");
        require(gcShare.transferFrom(msg.sender, address(this), amount), "gc");
        bool asGuarantor = isGuarantor[msg.sender];
        bool pricedGuarantor = asGuarantor && guaranteePrice[msg.sender] > 0;
        uint256 pid = ++positionIdSeq;
        positions[pid] = StakePosition({
            owner: msg.sender,
            amount: amount,
            lockStart: block.timestamp,
            unlockTime: asGuarantor ? type(uint256).max : unlockTime,
            unstakeAt: 0,
            active: true,
            guarantorLock: asGuarantor,
            guarantorSince: pricedGuarantor ? block.timestamp : 0,
            guarantorUntil: 0,
            projectId: projectId
        });
        stakedByAddress[msg.sender] += amount;
        totalStaked += amount;
        emit Staked(msg.sender, pid, amount, asGuarantor ? type(uint256).max : unlockTime, projectId);
    }

    function unstake(uint256 positionId) external {
        StakePosition storage p = positions[positionId];
        require(p.active, "inactive");
        require(p.owner == msg.sender, "owner");
        require(!_unstakeBreaksOpenVote(msg.sender, p.unlockTime, p.amount), "vote");
        if (p.guarantorLock) require(bankrupt || ventureDone, "guarantor");
        else require(block.timestamp >= p.unlockTime, "locked");
        p.unstakeAt = block.timestamp;
        p.active = false;
        stakedByAddress[msg.sender] -= p.amount;
        totalStaked -= p.amount;
        require(gcShare.transfer(msg.sender, p.amount), "gc");
        emit Unstaked(msg.sender, positionId, p.amount);
    }

    /// @dev 可解除时间晚于投票截至时间的在押数量，才算这项投票的资格
    function votingStake(address user, uint256 deadline) public view returns (uint256 sum) {
        for (uint256 pid = 1; pid <= positionIdSeq; pid++) {
            StakePosition storage p = positions[pid];
            if (!p.active || p.owner != user) continue;
            if (p.unlockTime > deadline) sum += p.amount;
        }
    }

    /// @dev 已投过票、且这笔质押还在凑该票的 1 GC份额 时，截止前不能取回
    function _unstakeBreaksOpenVote(address user, uint256 unlockTime, uint256 amount) internal view returns (bool) {
        if (_voteNeedsStake(ventureVote.open, ventureVote.deadline, ventureVoted[ventureEpoch][user], user, unlockTime, amount)) {
            return true;
        }
        if (_voteNeedsStake(bankruptcyVote.open, bankruptcyVote.deadline, bankruptcyVoted[bankruptcyEpoch][user], user, unlockTime, amount)) {
            return true;
        }
        if (_voteNeedsStake(terminateProxyVote.open, terminateProxyVote.deadline, terminateProxyVoted[terminateProxyEpoch][user], user, unlockTime, amount)) {
            return true;
        }
        for (uint256 id = 1; id <= withdrawRequestSeq; id++) {
            EquityWithdrawRequest storage r = withdrawRequests[id];
            if (r.amount == 0 || r.executed || r.closed || block.timestamp >= r.deadline) continue;
            if (_voteNeedsStake(true, r.deadline, withdrawVoted[id][user], user, unlockTime, amount)) return true;
        }
        return false;
    }

    function _voteNeedsStake(
        bool open,
        uint256 deadline,
        bool voted,
        address user,
        uint256 unlockTime,
        uint256 amount
    ) internal view returns (bool) {
        if (!open || !voted || block.timestamp >= deadline || unlockTime <= deadline) return false;
        return votingStake(user, deadline) - amount < MIN_STAKE;
    }

    function contribute(uint256 amount, uint256 periodStart, uint256 periodEnd, uint256 projectId) external onlyProxy {
        require(amount > 0, "amount");
        require(periodEnd > periodStart, "period");
        require(usdt.transferFrom(msg.sender, address(this), amount), "usdt");

        uint256 toGcEquity = amount / 3;
        uint256 dividendBase = amount - toGcEquity;
        // 线上结算的三分之一进入GC股本并留在池中。GC股本丰腴时，结算会抬升报价；报价只升不降。
        gcEquity += toGcEquity;

        uint256 stakerIdle = _splitStakerDividend(dividendBase, periodStart, periodEnd, projectId);
        // 分红期内没有票权的部分进入GC股本。池子按面值溢出时抬升报价
        gcEquity += stakerIdle;
        totalHistoricalDividends += dividendBase - stakerIdle;
        _settleBooks();
        emit Contributed(amount, toGcEquity, dividendBase, projectId);
    }

    /// @dev 本土货币结算不转入 USDT。三分之一仍先记入GC股本并走抬价，报价只升不降。随后记成已领取完成的特殊借出，不留在可兑付余额里。
    function settleNative(uint256 amount, uint256 periodStart, uint256 periodEnd) external onlyProxy {
        require(amount > 0, "amount");
        require(periodEnd > periodStart, "period");
        uint256 toGcEquity = amount / 3;
        uint256 requestId = 0;
        if (toGcEquity > 0) {
            gcEquity += toGcEquity;
            _maybeRaiseQuote();
            gcEquity -= toGcEquity;
            localBorrowSeq++;
            requestId = localBorrowSeq;
            localBorrows[requestId] = LocalSettlementBorrow({ amount: toGcEquity, claimed: true });
        }
        emit LocalSettlement(requestId, amount, toGcEquity);
    }

    function _overlap(uint256 startA, uint256 endA, uint256 startB, uint256 endB) internal pure returns (uint256) {
        uint256 start = startA > startB ? startA : startB;
        uint256 end = endA < endB ? endA : endB;
        if (end <= start) return 0;
        return end - start;
    }

    /// @dev 票权 = 数量 × 质押秒数。担保价大于 0 的持续秒数再计一次，时间系数成为 2。更早的秒数仍是 1
    function _stakeWeight(StakePosition storage p, uint256 periodStart, uint256 periodEnd) internal view returns (uint256) {
        uint256 lockEnd = p.active ? block.timestamp : p.unstakeAt;
        uint256 secondsIn = _overlap(p.lockStart, lockEnd, periodStart, periodEnd);
        if (secondsIn == 0) return 0;
        return p.amount * (secondsIn + _guarantorBonusSeconds(p, lockEnd, periodStart, periodEnd));
    }

    /// @dev 只取该仓位上「担保价大于 0」时段与这笔分红账单的重叠秒数
    function _guarantorBonusSeconds(
        StakePosition storage p,
        uint256 lockEnd,
        uint256 periodStart,
        uint256 periodEnd
    ) internal view returns (uint256) {
        if (p.guarantorSince == 0) return 0;
        uint256 bonusEnd = p.guarantorUntil == 0 ? block.timestamp : p.guarantorUntil;
        uint256 start = p.guarantorSince > p.lockStart ? p.guarantorSince : p.lockStart;
        uint256 end = bonusEnd < lockEnd ? bonusEnd : lockEnd;
        return _overlap(start, end, periodStart, periodEnd);
    }

    /// @return idle 分红区间内没有任何票权时的整笔；有人则按票权分完，只有一人时拿走全部
    /// @dev projectId 为 0 按全体分；不为 0 时优先只分给该项目的定向投资人，该项目无人有票权则回到全体
    function _splitStakerDividend(
        uint256 total,
        uint256 periodStart,
        uint256 periodEnd,
        uint256 projectId
    ) internal returns (uint256 idle) {
        if (total == 0) return 0;
        uint256 periodEndCapped = periodEnd < block.timestamp ? periodEnd : block.timestamp;
        if (periodEndCapped <= periodStart) return total;

        (uint256 weightSum, uint256 lastPid) = _dividendWeight(periodStart, periodEndCapped, projectId);
        if (weightSum == 0 && projectId != 0) {
            projectId = 0;
            (weightSum, lastPid) = _dividendWeight(periodStart, periodEndCapped, 0);
        }
        if (weightSum == 0) return total;

        uint256 paid;
        for (uint256 pid = 1; pid <= positionIdSeq; pid++) {
            StakePosition storage p = positions[pid];
            if (projectId != 0 && p.projectId != projectId) continue;
            uint256 w = _stakeWeight(p, periodStart, periodEndCapped);
            if (w == 0) continue;
            uint256 share = pid == lastPid ? total - paid : (total * w) / weightSum;
            gcProfitOf[p.owner] += share;
            gcProfit += share;
            paid += share;
        }
        return 0;
    }

    function _dividendWeight(uint256 periodStart, uint256 periodEnd, uint256 projectId)
        internal
        view
        returns (uint256 weightSum, uint256 lastPid)
    {
        for (uint256 pid = 1; pid <= positionIdSeq; pid++) {
            StakePosition storage p = positions[pid];
            if (projectId != 0 && p.projectId != projectId) continue;
            uint256 w = _stakeWeight(p, periodStart, periodEnd);
            if (w == 0) continue;
            weightSum += w;
            lastPid = pid;
        }
    }

    function claim() external {
        uint256 amt = gcProfitOf[msg.sender];
        require(amt > 0, "none");
        gcProfitOf[msg.sender] = 0;
        gcProfit -= amt;
        require(usdt.transfer(msg.sender, amt), "usdt");
    }

    function bidGuarantee(uint256 amount) external {
        require(!ventureDone && !bankrupt, "closed");
        require(amount > 0, "amount");
        require(usdt.transferFrom(msg.sender, address(this), amount), "usdt");
        if (!isGuarantor[msg.sender]) {
            require(guarantorEligible(msg.sender), "stake year");
            isGuarantor[msg.sender] = true;
            guarantorList.push(msg.sender);
        }
        _lockGuarantorStakes(msg.sender);
        guaranteePrice[msg.sender] += amount;
        _beginGuarantorBonus(msg.sender);
    }

    /// @dev 仍在押，且该笔锁定已连续满 1 年
    function guarantorEligible(address account) public view returns (bool) {
        for (uint256 pid = 1; pid <= positionIdSeq; pid++) {
            StakePosition storage p = positions[pid];
            if (!p.active || p.owner != account) continue;
            if (block.timestamp >= p.lockStart + GUARANTOR_STAKE_PERIOD) return true;
        }
        return false;
    }

    /// @dev 破产后先兑完挂着的公价卖单。池子够把这些单全部兑完，才解除本人的担保身份
    function releaseGuarantor() external {
        require(bankrupt, "solvent");
        require(isGuarantor[msg.sender], "identity");
        _payPublicOrders();
        require(!hasActivePublicOrder(), "orders");
        isGuarantor[msg.sender] = false;
        emit GuarantorReleased(msg.sender);
    }

    /// @dev 担保人已有仓位改为破产清算或创业成功后才能解除
    function _lockGuarantorStakes(address account) internal {
        for (uint256 pid = 1; pid <= positionIdSeq; pid++) {
            StakePosition storage p = positions[pid];
            if (!p.active || p.owner != account) continue;
            p.guarantorLock = true;
            p.unlockTime = type(uint256).max;
        }
    }

    /// @dev 担保价变为大于 0 的时刻起，已在押仓位开始记系数 2。不改写这一刻之前的质押
    function _beginGuarantorBonus(address account) internal {
        if (guaranteePrice[account] == 0) return;
        for (uint256 pid = 1; pid <= positionIdSeq; pid++) {
            StakePosition storage p = positions[pid];
            if (!p.active || p.owner != account || p.guarantorSince != 0) continue;
            p.guarantorSince = block.timestamp;
        }
    }

    /// @dev 破产或创业成功时结束系数 2。这一刻之前的账单仍按当时的担保时段计算
    function _endGuarantorBonus() internal {
        for (uint256 pid = 1; pid <= positionIdSeq; pid++) {
            StakePosition storage p = positions[pid];
            if (p.guarantorSince != 0 && p.guarantorUntil == 0) p.guarantorUntil = block.timestamp;
        }
    }

    /// @dev 投票固定 7 天。资格在申请时锁定，之后新质押不能加入这轮。
    function requestEquityWithdraw(uint256 amount) external onlyProxy {
        _requestEquityWithdraw(amount);
    }

    /// @dev 旧调用会传入截至时间。这里忽略它，投票始终是 7 天。
    function requestEquityWithdraw(uint256 amount, uint256) external onlyProxy {
        _requestEquityWithdraw(amount);
    }

    function _requestEquityWithdraw(uint256 amount) internal {
        require(amount > 0 && amount <= borrowableEquity(), "amount");
        uint256 deadline = block.timestamp + VOTE_PERIOD;
        withdrawRequestSeq++;
        uint256 id = withdrawRequestSeq;
        withdrawRequests[id] = EquityWithdrawRequest({
            requester: msg.sender,
            amount: amount,
            deadline: deadline,
            yesVotes: 0,
            noVotes: 0,
            executed: false,
            closed: false
        });
        _snapshotWithdrawVoters(id, deadline);
    }

    function _snapshotWithdrawVoters(uint256 requestId, uint256 deadline) internal {
        for (uint256 pid = 1; pid <= positionIdSeq; pid++) {
            address owner = positions[pid].owner;
            if (!positions[pid].active || withdrawEligible[requestId][owner]) continue;
            if (votingStake(owner, deadline) < MIN_STAKE) continue;
            withdrawEligible[requestId][owner] = true;
            withdrawEligibleCount[requestId] += 1;
        }
    }

    /// @dev 只统计申请时锁定的地址，每个地址一票。结果已定时立刻结束。
    function voteEquityWithdraw(uint256 requestId, bool yes) external {
        EquityWithdrawRequest storage r = withdrawRequests[requestId];
        require(r.amount > 0, "none");
        require(!r.executed, "done");
        require(!r.closed, "ended");
        require(block.timestamp < r.deadline, "ended");
        require(withdrawEligible[requestId][msg.sender], "stake");
        require(!withdrawVoted[requestId][msg.sender], "voted");
        withdrawVoted[requestId][msg.sender] = true;
        if (yes) r.yesVotes += 1;
        else r.noVotes += 1;
        emit EquityWithdrawVoted(requestId, msg.sender, yes);
        _closeWithdrawIfDecided(requestId);
    }

    /// @dev 剩下的票改变不了结果时结束。通过则马上拨付，通不过则关闭。
    function _closeWithdrawIfDecided(uint256 requestId) internal {
        EquityWithdrawRequest storage r = withdrawRequests[requestId];
        uint256 total = withdrawEligibleCount[requestId];
        if (total == 0) return;
        uint256 remaining = total - (r.yesVotes + r.noVotes);
        if (r.yesVotes > r.noVotes + remaining) {
            _payEquityWithdraw(requestId);
            return;
        }
        if (r.yesVotes + remaining <= r.noVotes) r.closed = true;
    }

    function withdrawClosed(uint256 requestId) external view returns (bool) {
        return withdrawRequests[requestId].closed;
    }

    function executeEquityWithdraw(uint256 requestId) external {
        EquityWithdrawRequest storage r = withdrawRequests[requestId];
        require(r.amount > 0, "none");
        require(!r.executed, "done");
        require(!r.closed, "ended");
        require(block.timestamp >= r.deadline, "early");
        if (withdrawEligibleCount[requestId] > 0) require(r.yesVotes > r.noVotes, "votes");
        _payEquityWithdraw(requestId);
    }

    function _payEquityWithdraw(uint256 requestId) internal {
        EquityWithdrawRequest storage r = withdrawRequests[requestId];
        _settleBooks();
        require(r.amount <= gcEquity, "pool");
        r.executed = true;
        r.closed = true;
        gcEquity -= r.amount;
        require(usdt.transfer(proxy, r.amount), "usdt");
        emit EquityWithdrawExecuted(requestId, r.amount, proxy);
    }

    function borrowableEquity() public view returns (uint256) {
        uint256 need = _publicSellLiability();
        if (gcEquity <= need) return 0;
        return gcEquity - need;
    }

    function _publicSellLiability() internal view returns (uint256 need) {
        for (uint256 id = 1; id <= orderIdSeq; id++) {
            SellOrder storage o = sellOrders[id];
            if (!o.active || !o.isPublic) continue;
            uint256 px = bankrupt ? quote : o.price;
            if (px == 0) continue;
            need += (o.amount * px) / ONE;
        }
    }

    /// @dev 还有未兑完的公价卖单
    function hasActivePublicOrder() internal view returns (bool) {
        for (uint256 id = 1; id <= orderIdSeq; id++) {
            if (sellOrders[id].active && sellOrders[id].isPublic) return true;
        }
        return false;
    }

    /// @dev 仍有挂出满 1 年、GC股本尚未兑完的公价卖单
    function hasStalePublicOrder() public view returns (bool) {
        for (uint256 id = 1; id <= orderIdSeq; id++) {
            SellOrder storage o = sellOrders[id];
            if (o.active && o.isPublic && block.timestamp >= o.createdAt + PUBLIC_ORDER_UNPAID) return true;
        }
        return false;
    }

    /// @dev 同一类型结束后锁定一个投票期，锁定期内不能再发起这一类
    function specialVoteLocked(uint256 closedAt) internal view returns (bool) {
        return closedAt != 0 && block.timestamp < closedAt + VOTE_PERIOD;
    }

    function bankruptcyProposable() internal view returns (bool) {
        return !bankrupt && !bankruptcyVote.open && !specialVoteLocked(bankruptcyClosedAt) && hasStalePublicOrder();
    }

    function proposeBankruptcy() external {
        require(!specialVoteLocked(bankruptcyClosedAt), "lock");
        require(bankruptcyProposable(), "condition");
        require(!ventureVote.open && !terminateProxyVote.open, "venture");
        uint256 deadline = block.timestamp + VOTE_PERIOD;
        require(votingStake(msg.sender, deadline) >= MIN_STAKE, "stake");
        bankruptcyEpoch++;
        bankruptcyVote = BankruptcyVote({
            proposer: msg.sender,
            deadline: deadline,
            yesVotes: 0,
            noVotes: 0,
            open: true
        });
        emit BankruptcyProposed(msg.sender, bankruptcyVote.deadline);
    }

    /// @dev 按地址计票。质押解锁期晚于投票截至即有一票，1 枚与更多枚都是一票
    function voteBankruptcy(bool yes) external {
        require(bankruptcyVote.open, "none");
        require(block.timestamp < bankruptcyVote.deadline, "ended");
        require(!bankruptcyVoted[bankruptcyEpoch][msg.sender], "voted");
        require(votingStake(msg.sender, bankruptcyVote.deadline) >= MIN_STAKE, "stake");
        bankruptcyVoted[bankruptcyEpoch][msg.sender] = true;
        if (yes) bankruptcyVote.yesVotes += 1;
        else bankruptcyVote.noVotes += 1;
        emit BankruptcyVoted(msg.sender, yes);
    }

    /// @dev 截至时先兑付。兑完后已没有满 1 年的公价卖单，则不清算；还剩至少一笔且赞成多于反对才清算
    function closeBankruptcy() external {
        require(bankruptcyVote.open, "none");
        require(block.timestamp >= bankruptcyVote.deadline, "early");
        _payPublicOrders();
        bool pass = bankruptcyVote.yesVotes > bankruptcyVote.noVotes && hasStalePublicOrder();
        bankruptcyVote.open = false;
        bankruptcyClosedAt = block.timestamp;
        if (pass) _executeBankruptcy();
    }

    /// @dev GC股本按挂单价兑付未成交公价卖单。本笔若兑完所有满 1 年的挂单，终止破产投票
    function settlePublicOrders() external {
        _settleBooks();
    }

    function _enqueuePublicSell(address seller, uint256 amount) internal returns (uint256 id) {
        _requireHangCoversFee((amount * quote) / ONE);
        id = ++orderIdSeq;
        sellOrders[id] = SellOrder({
            seller: seller,
            amount: amount,
            price: quote,
            createdAt: block.timestamp,
            active: true,
            isPublic: true,
            allowPartial: true
        });
        openSellGcc[seller] += amount;
    }

    function _enqueueBuy(
        address buyer,
        uint256 amount,
        uint256 cost,
        uint256 price,
        bool isPublic,
        bool allowPartial
    ) internal returns (uint256 id) {
        _requireHangCoversFee(cost);
        id = ++buyIdSeq;
        buyOrders[id] = BuyOrder({
            buyer: buyer,
            amount: amount,
            usdtLocked: cost,
            price: price,
            createdAt: block.timestamp,
            active: true,
            isPublic: isPublic,
            allowPartial: allowPartial
        });
    }

    /// @dev 兑付已经挂着的公价买卖。当场付清的兑出和兑入不进入这里。
    function _settleBooks() internal {
        _payPublicOrders();
        _fillPublicBuys();
        _payPublicOrders();
        _maybeRaiseQuote();
    }

    function _fillPublicBuys() internal {
        for (uint256 id = 1; id <= buyIdSeq; id++) {
            BuyOrder storage b = buyOrders[id];
            if (!b.active || !b.isPublic || inventory == 0) continue;
            uint256 fill = inventory < b.amount ? inventory : b.amount;
            uint256 pay = (fill * b.price) / ONE;
            if (pay > b.usdtLocked) {
                fill = (b.usdtLocked * ONE) / b.price;
                if (fill < b.amount && ((fill + 1) * b.price) / ONE <= b.usdtLocked) fill += 1;
                if (fill > inventory) fill = inventory;
                if (fill > b.amount) fill = b.amount;
                pay = (fill * b.price) / ONE;
            }
            if (fill == 0 || pay == 0 || pay > b.usdtLocked) continue;
            uint256 fee = _settlementFee();
            if (fee >= pay) continue;
            inventory -= fill;
            b.amount -= fill;
            b.usdtLocked -= pay;
            gcEquity += pay - fee;
            if (fee > 0) require(usdt.transfer(msg.sender, fee), "usdt");
            if (b.amount == 0) {
                b.active = false;
                if (b.usdtLocked > 0) {
                    uint256 dust = b.usdtLocked;
                    b.usdtLocked = 0;
                    require(usdt.transfer(b.buyer, dust), "usdt");
                }
            }
            require(gcShare.transfer(b.buyer, fill), "gc");
            emit OrderFilled(address(0), b.buyer, 0, id, fill, pay);
        }
    }

    function _payPublicOrders() internal {
        if (quote == 0) return;
        if (bankrupt) {
            _fillPublicOrders(true);
            return;
        }
        (, bool clearedStale) = _fillPublicOrders(false);
        if (bankruptcyVote.open && clearedStale && !hasStalePublicOrder()) {
            bankruptcyVote.open = false;
            bankruptcyClosedAt = block.timestamp;
            emit BankruptcyVoteTerminated();
        }
    }

    /// @param useCurrentQuote 破产结算按当时机制定价；日常兑付按挂单价
    function _fillPublicOrders(bool useCurrentQuote) internal returns (uint256 gcRedeemed, bool clearedStale) {
        for (uint256 id = 1; id <= orderIdSeq; id++) {
            SellOrder storage o = sellOrders[id];
            if (!o.active || !o.isPublic) continue;
            uint256 px = useCurrentQuote ? quote : o.price;
            if (px == 0) continue;
            bool wasStale = block.timestamp >= o.createdAt + PUBLIC_ORDER_UNPAID;
            // (池子 × ONE) / 单价 会少算 1 个最小单位：单价不能被 ONE 整除时，池子够付却得到 0
            uint256 fill = (gcEquity * ONE) / px;
            if (fill > o.amount) fill = o.amount;
            else if (fill < o.amount) {
                uint256 nextPay = ((fill + 1) * px) / ONE;
                if (nextPay > 0 && nextPay <= gcEquity) fill += 1;
            }
            if (fill == 0) continue;
            uint256 pay = (fill * px) / ONE;
            uint256 fee = _settlementFee();
            if (fee >= pay) continue;
            gcEquity -= pay;
            o.amount -= fill;
            openSellGcc[o.seller] -= fill;
            if (o.amount == 0) {
                o.active = false;
                if (wasStale) clearedStale = true;
            }
            inventory += fill;
            gcRedeemed += fill;
            _paySettlement(o.seller, pay, fee);
        }
    }

    /// @dev 系统兑付挂单的 gas 费。gasprice 为 0 时不扣。
    function _settlementFee() internal view returns (uint256) {
        if (tx.gasprice == 0) return 0;
        return (SETTLEMENT_GAS * tx.gasprice) / 1e12;
    }

    /// @dev 新挂单必须多于当时的手续费。费用低于 SETTLEMENT_GAS 时，仍按这个最低金额拒绝尘埃单。
    function _minHangPay() internal view returns (uint256) {
        uint256 fee = _settlementFee();
        return fee > SETTLEMENT_GAS ? fee : SETTLEMENT_GAS;
    }

    function _requireHangCoversFee(uint256 pay) internal view {
        require(pay > _minHangPay(), unicode"低于手续费");
    }

    /// @dev 兑付金额离开GC股本。gas 费转给发起兑付的地址，其余给卖家。卖家自己兑付时不再拆成两笔。
    function _paySettlement(address seller, uint256 pay, uint256 fee) internal {
        if (fee == 0 || msg.sender == seller) {
            require(usdt.transfer(seller, pay), "usdt");
            return;
        }
        require(usdt.transfer(seller, pay - fee), "usdt");
        require(usdt.transfer(msg.sender, fee), "usdt");
    }

    function _executeBankruptcy() internal {
        require(!bankrupt, "bankrupt");
        bankrupt = true;
        _endGuarantorBonus();
        uint256 merged;
        for (uint256 i = 0; i < guarantorList.length; i++) {
            address g = guarantorList[i];
            merged += guaranteePrice[g];
            guaranteePrice[g] = 0;
        }
        gcEquity += merged;
        (uint256 gcRedeemed,) = _fillPublicOrders(true);
        emit BankruptcySettled(merged, quote, gcRedeemed);
    }

    function ventureReady() internal view returns (bool) {
        return gcEquity >= TOTAL_EQUITY_CAPITAL;
    }

    function claimVentureGift() external {
        require(ventureDone, "venture");
        require(!ventureGiftClaimed[msg.sender], "claimed");
        uint256 holding = gcShare.balanceOfAt(msg.sender, ventureSnapId) + ventureHoldingExtra[msg.sender];
        require(holding > 0 && ventureGiftSupply > 0, "holding");
        uint256 share = (ventureGiftUsdt * holding) / ventureGiftSupply;
        ventureGiftClaimed[msg.sender] = true;
        if (share == 0) return;
        ventureGiftPaid += share;
        require(usdt.transfer(msg.sender, share), "usdt");
        emit VentureGiftClaimed(msg.sender, holding, share);
    }

    function proposeVenture() external {
        require(!specialVoteLocked(ventureClosedAt), "lock");
        require(!ventureDone && !ventureVote.open && !bankruptcyVote.open && !terminateProxyVote.open, "closed");
        require(ventureReady(), "condition");
        uint256 deadline = block.timestamp + VOTE_PERIOD;
        require(votingStake(msg.sender, deadline) >= MIN_STAKE, "stake");
        ventureEpoch++;
        ventureVote = VentureVote({
            proposer: msg.sender,
            deadline: deadline,
            yesVotes: 0,
            noVotes: 0,
            open: true
        });
        emit VentureProposed(msg.sender, deadline);
    }

    function voteVenture(bool yes) external {
        require(ventureVote.open, "none");
        require(block.timestamp < ventureVote.deadline, "ended");
        require(!ventureVoted[ventureEpoch][msg.sender], "voted");
        require(votingStake(msg.sender, ventureVote.deadline) >= MIN_STAKE, "stake");
        ventureVoted[ventureEpoch][msg.sender] = true;
        if (yes) ventureVote.yesVotes += 1;
        else ventureVote.noVotes += 1;
        emit VentureVoted(msg.sender, yes);
    }

    /// @dev 截至时GC股本仍丰盈且外面仍有 GC份额，才赠送GC股本并清退担保。担保价退回本人
    function closeVenture() external {
        require(ventureVote.open, "none");
        require(!bankruptcyVote.open, "bankruptcy");
        require(block.timestamp >= ventureVote.deadline, "early");
        bool pass = ventureVote.yesVotes > ventureVote.noVotes && ventureReady() && outstandingGcc() > 0;
        ventureVote.open = false;
        ventureClosedAt = block.timestamp;
        if (pass) _clearGuarantors();
    }

    /// @dev 创业成功之后才能发起。通过后该地址失去代理身份，不改成另一个地址，也不划转资产
    function proposeTerminateProxy(address target) external {
        require(ventureDone, "venture");
        require(!specialVoteLocked(terminateProxyClosedAt), "lock");
        require(!terminateProxyVote.open && !bankruptcyVote.open && !ventureVote.open, "open");
        require(target != address(0) && target == proxy, "target");
        uint256 deadline = block.timestamp + VOTE_PERIOD;
        require(votingStake(msg.sender, deadline) >= MIN_STAKE, "stake");
        terminateProxyEpoch++;
        terminateProxyVote = TerminateProxyVote({
            proposer: msg.sender,
            target: target,
            deadline: deadline,
            yesVotes: 0,
            noVotes: 0,
            open: true
        });
        emit TerminateProxyProposed(msg.sender, target, deadline);
    }

    function voteTerminateProxy(bool yes) external {
        require(terminateProxyVote.open, "none");
        require(block.timestamp < terminateProxyVote.deadline, "ended");
        require(!terminateProxyVoted[terminateProxyEpoch][msg.sender], "voted");
        require(votingStake(msg.sender, terminateProxyVote.deadline) >= MIN_STAKE, "stake");
        terminateProxyVoted[terminateProxyEpoch][msg.sender] = true;
        if (yes) terminateProxyVote.yesVotes += 1;
        else terminateProxyVote.noVotes += 1;
        emit TerminateProxyVoted(msg.sender, yes);
    }

    function closeTerminateProxy() external {
        require(terminateProxyVote.open, "none");
        require(block.timestamp >= terminateProxyVote.deadline, "early");
        bool pass = terminateProxyVote.yesVotes > terminateProxyVote.noVotes
            && ventureDone
            && terminateProxyVote.target == proxy
            && proxy != address(0);
        address target = terminateProxyVote.target;
        terminateProxyVote.open = false;
        terminateProxyClosedAt = block.timestamp;
        if (pass) {
            proxy = address(0);
            emit ProxyTerminated(target);
        }
    }

    function _clearGuarantors() internal {
        require(!ventureDone, "done");
        _snapshotVentureHoldings();
        ventureDone = true;
        ventureClearedAt = block.timestamp;
        _endGuarantorBonus();
        uint256 refunded;
        for (uint256 i = 0; i < guarantorList.length; i++) {
            address g = guarantorList[i];
            isGuarantor[g] = false;
            uint256 amt = guaranteePrice[g];
            if (amt == 0) continue;
            guaranteePrice[g] = 0;
            refunded += amt;
            require(usdt.transfer(g, amt), "usdt");
        }
        emit VentureCleared(refunded, ventureGiftUsdt, ventureGiftSupply);
    }

    function _snapshotVentureHoldings() internal {
        ventureSnapId = gcShare.snapshot();
        for (uint256 pid = 1; pid <= positionIdSeq; pid++) {
            if (positions[pid].active) _noteVentureHolder(positions[pid].owner);
        }
        for (uint256 id = 1; id <= orderIdSeq; id++) {
            if (sellOrders[id].active) _noteVentureHolder(sellOrders[id].seller);
        }
        ventureGiftSupply = outstandingGcc();
        ventureGiftUsdt = gcEquity;
        gcEquity = 0;
    }

    function _noteVentureHolder(address owner) internal {
        if (owner == address(0) || ventureExtraSeen[owner]) return;
        ventureExtraSeen[owner] = true;
        ventureHoldingExtra[owner] = stakedByAddress[owner] + openSellGcc[owner];
    }

    function donateUsdtDividend(
        uint256 amount,
        uint256 periodStart,
        uint256 periodEnd
    ) external {
        require(amount > 0, "amount");
        require(periodEnd > periodStart, "period");
        require(usdt.transferFrom(msg.sender, address(this), amount), "usdt");
        uint256 idle = _splitStakerDividend(amount, periodStart, periodEnd, 0);
        if (idle > 0) gcEquity += idle;
        totalHistoricalDividends += amount - idle;
        _settleBooks();
    }

    /// @notice 直接向GC股本捐赠 USDT，可附带留言；全额计入GC股本，并留一条账单
    function donateToEquity(uint256 amount, string calldata note) external {
        require(amount > 0, "amount");
        require(bytes(note).length <= 200, "note");
        require(usdt.transferFrom(msg.sender, address(this), amount), "usdt");
        gcEquity += amount;
        donationSeq++;
        donations[donationSeq] = Donation({
            donor: msg.sender,
            amount: amount,
            at: block.timestamp,
            note: note
        });
        _settleBooks();
        emit Donated(donationSeq, msg.sender, amount, note);
    }

    /// @notice 捐赠账单详情（显式 getter，方便前端读 string 留言）
    function donationInfo(uint256 id)
        external
        view
        returns (address donor, uint256 amount, uint256 at, string memory note)
    {
        Donation storage d = donations[id];
        return (d.donor, d.amount, d.at, d.note);
    }

    function markNativeDividendPaid(uint256 nativeDividendId, address user) external onlyProxy {
        _markNativePaid(nativeDividendId, user);
    }

    /// @dev 本土渠道批量「已兑付」链上标记，单次最多 NATIVE_MARK_BATCH_MAX，节省 tx 次数
    function markNativeDividendPaidBatch(
        uint256[] calldata nativeDividendIds,
        address[] calldata users
    ) external onlyProxy {
        require(nativeDividendIds.length == users.length, "len");
        require(
            nativeDividendIds.length > 0 && nativeDividendIds.length <= NATIVE_MARK_BATCH_MAX,
            "batch"
        );
        for (uint256 i = 0; i < users.length; i++) {
            _markNativePaid(nativeDividendIds[i], users[i]);
        }
        emit NativeDividendBatchPaid(users.length);
    }

    function _markNativePaid(uint256 nativeDividendId, address user) internal {
        require(user != address(0), "user");
        require(!nativeDividendPaid[nativeDividendId][user], "paid");
        nativeDividendPaid[nativeDividendId][user] = true;
        nativeLineIdSeq++;
        nativeLines[nativeLineIdSeq] = NativeLine({
            nativeDividendId: nativeDividendId,
            user: user,
            paid: true
        });
        emit NativeDividendPaid(nativeLineIdSeq, nativeDividendId, user);
    }

    /// @dev 用它确认当前实现版本
    function version() external pure virtual returns (string memory) {
        return "1.1.0-gc";
    }
}
