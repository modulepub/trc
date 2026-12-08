// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IVentureExchange {
    function proxy() external view returns (address);
    function ventureDone() external view returns (bool);
    function stakedByAddress(address account) external view returns (uint256);
    function openSellGcc(address account) external view returns (uint256);
}

interface IGCShare {
    function balanceOf(address account) external view returns (uint256);
}

interface IGoldOracle {
    function pricePerGram() external view returns (uint256);
}

/// @dev 创业成功之后的积分。1 积分锚定 1 克黄金。兑换合约负责赠送GC股本和清退担保。
contract GCLedger {
    uint256 public constant ONE = 1e6;
    uint256 public constant INITIAL_GOLD_PRICE = 80 * ONE;

    IVentureExchange public exchange;
    IGCShare public gcShare;

    uint256 public goldPricePerGram;
    address public goldOracle;
    uint256 public pointsPool;
    uint256 public profitCount;
    mapping(address => uint256) public pointsOf;

    uint256[48] private __gap;

    event GoldPriceUpdated(uint256 pricePerGram);
    event ProfitPosted(address indexed member, uint256 usdtAmount, uint256 points, bool toMember);
    event PointsTransferred(address indexed from, address indexed to, uint256 amount);

    /// @dev TRC 不提供代理升级（白皮书 §4.6）：部署即定稿。
    constructor(address exchange_, address gc_) {
        require(exchange_ != address(0) && gc_ != address(0), "zero");
        exchange = IVentureExchange(exchange_);
        gcShare = IGCShare(gc_);
        goldPricePerGram = INITIAL_GOLD_PRICE;
    }

    function setGoldOracle(address next) external {
        require(msg.sender == exchange.proxy(), "proxy");
        goldOracle = next;
    }

    /// @dev 查到大于 0 的价格才更新。预言机没有设置、调用失败或返回 0，都保持上一次
    function syncGoldPrice() public {
        if (goldOracle == address(0)) return;
        try IGoldOracle(goldOracle).pricePerGram() returns (uint256 px) {
            if (px > 0 && px != goldPricePerGram) {
                goldPricePerGram = px;
                emit GoldPriceUpdated(px);
            }
        } catch {}
    }

    function transferPoints(address to, uint256 amount) external {
        require(to != address(0) && to != msg.sender, "to");
        require(pointsOf[msg.sender] >= amount, "points");
        pointsOf[msg.sender] -= amount;
        pointsOf[to] += amount;
        emit PointsTransferred(msg.sender, to, amount);
    }

    function transferPoolPoints(address to, uint256 amount) external {
        require(msg.sender == exchange.proxy(), "proxy");
        require(to != address(0), "to");
        require(pointsPool >= amount, "points");
        pointsPool -= amount;
        pointsOf[to] += amount;
        emit PointsTransferred(address(this), to, amount);
    }

    /// @dev 服务公司把一笔富余记成积分。会员消费且当时持有 GC份额 的，转给该账户
    function postProfit(address member, uint256 usdtAmount, bool memberSpend) external {
        require(exchange.ventureDone(), "venture");
        require(msg.sender == exchange.proxy(), "proxy");
        require(usdtAmount > 0, "amount");
        syncGoldPrice();
        uint256 pts = (usdtAmount * ONE) / goldPricePerGram;
        require(pts > 0, "points");
        bool toMember = memberSpend && member != address(0) && _holdsGcc(member);
        if (toMember) pointsOf[member] += pts;
        else pointsPool += pts;
        profitCount += 1;
        emit ProfitPosted(member, usdtAmount, pts, toMember);
    }

    function _holdsGcc(address account) internal view returns (bool) {
        return gcShare.balanceOf(account) > 0
            || exchange.stakedByAddress(account) > 0
            || exchange.openSellGcc(account) > 0;
    }

    /// @dev 用它确认当前实现版本
    function version() external pure virtual returns (string memory) {
        return "1.1.0-gc";
    }
}
