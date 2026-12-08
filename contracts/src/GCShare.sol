// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// @dev GC份额：TRC20，固定供应 2 亿枚，6 位小数，铸币权可废弃
contract GCShare {
    string public constant name = unicode"GC份额";
    string public constant symbol = "GC";
    uint8 public constant decimals = 6;

    uint256 public immutable totalSupply;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    struct Checkpoint {
        uint32 snapId;
        uint224 value;
    }

    uint32 public snapId;
    mapping(address => Checkpoint[]) private _ckpts;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);
    event Snapshot(uint32 id);

    constructor(uint256 initialSupply) {
        totalSupply = initialSupply;
        balanceOf[msg.sender] = initialSupply;
        _checkpoint(msg.sender, initialSupply);
    }

    /// @dev 递增快照编号。已有余额仍落在旧编号上，供创业成功冻结钱包持有量
    function snapshot() external returns (uint32 id) {
        snapId += 1;
        emit Snapshot(snapId);
        return snapId;
    }

    function balanceOfAt(address account, uint32 id) external view returns (uint256) {
        Checkpoint[] storage hs = _ckpts[account];
        uint256 n = hs.length;
        if (n == 0 || hs[0].snapId > id) return 0;
        uint256 lo = 0;
        uint256 hi = n;
        while (lo + 1 < hi) {
            uint256 mid = (lo + hi) / 2;
            if (hs[mid].snapId <= id) lo = mid;
            else hi = mid;
        }
        return hs[lo].value;
    }

    function transfer(address to, uint256 value) external returns (bool) {
        _transfer(msg.sender, to, value);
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
        _checkpoint(from, balanceOf[from]);
        _checkpoint(to, balanceOf[to]);
        emit Transfer(from, to, value);
    }

    function _checkpoint(address account, uint256 value) internal {
        Checkpoint[] storage hs = _ckpts[account];
        if (hs.length != 0 && hs[hs.length - 1].snapId == snapId) {
            hs[hs.length - 1].value = uint224(value);
        } else {
            hs.push(Checkpoint(snapId, uint224(value)));
        }
    }
}
