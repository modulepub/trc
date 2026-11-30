// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

contract Counter {
    uint256 private value;
    event Changed(address indexed who, uint256 next);

    function set(uint256 v) external {
        value = v;
        emit Changed(msg.sender, v);
    }

    function add(uint256 v) external returns (uint256) {
        value += v;
        emit Changed(msg.sender, value);
        return value;
    }

    function get() external view returns (uint256) {
        return value;
    }
}
