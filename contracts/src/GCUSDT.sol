// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IGCUsdtBuyer {
    function onUsdtReceived(address from, uint256 amount) external;
}

/// @dev 本地测试用结算币（6 位小数）。生产直接替换为链上 USDT 地址。
contract GCUSDT {
    string public constant name = "GC USDT";
    string public constant symbol = "USDT";
    uint8 public constant decimals = 6;

    address public owner;
    /// @dev 指向兑换合约后，transfer 到该地址会按公价换出 GCC。transferFrom 不回调，避免捐赠、挂单被当成兑换。
    address public exchange;

    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);

    constructor() {
        owner = msg.sender;
    }

    function setExchange(address next) external {
        require(msg.sender == owner, "owner");
        require(exchange == address(0) && next != address(0), "exchange");
        exchange = next;
    }

    function mint(address to, uint256 amount) external {
        balanceOf[to] += amount;
        emit Transfer(address(0), to, amount);
    }

    function transfer(address to, uint256 value) external returns (bool) {
        _transfer(msg.sender, to, value);
        if (to == exchange && msg.sender != exchange) {
            IGCUsdtBuyer(to).onUsdtReceived(msg.sender, value);
        }
        return true;
    }

    function approve(address spender, uint256 value) external returns (bool) {
        allowance[msg.sender][spender] = value;
        emit Approval(msg.sender, spender, value);
        return true;
    }

    function transferFrom(address from, address to, uint256 value) external returns (bool) {
        uint256 allowed = allowance[from][msg.sender];
        require(allowed >= value, "allowance");
        if (allowed != type(uint256).max) {
            allowance[from][msg.sender] = allowed - value;
        }
        _transfer(from, to, value);
        return true;
    }

    function _transfer(address from, address to, uint256 value) internal {
        require(to != address(0), "zero");
        uint256 bal = balanceOf[from];
        require(bal >= value, "balance");
        unchecked {
            balanceOf[from] = bal - value;
            balanceOf[to] += value;
        }
        emit Transfer(from, to, value);
    }
}
