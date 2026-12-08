// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IVoteSource {
    function bankruptcyVote() external view returns (address, uint256, uint256, uint256, bool);
    function ventureVote() external view returns (address, uint256, uint256, uint256, bool);
    function terminateProxyVote() external view returns (address, address, uint256, uint256, uint256, bool);
    function withdrawRequests(uint256 id)
        external
        view
        returns (address, uint256, uint256, uint256, uint256, bool, bool);
}

/// @notice 投票文档版本。正文只进事件；内容 hash 按 (kind, voteId) 绑定，一票只能绑一次。
/// 绑定人必须是该场投票的发起人。修订 = 新一场投票 + 新版本，同一个 key 串起来。
contract GCDocument {
    uint256 public constant MAX_TITLE = 120;
    uint256 public constant MAX_BODY = 3000;
    uint256 public constant MAX_NAME = 60;

    IVoteSource public immutable votes;

    /// @dev kind => voteId => 正文 hash。0 表示还没绑定
    mapping(uint8 => mapping(uint256 => bytes32)) public contentHashOf;
    /// @dev 同一个 key 的版本数，从 1 开始
    mapping(bytes32 => uint256) public versionOf;

    event DocumentVersion(
        bytes32 indexed key,
        uint8 kind,
        uint256 voteId,
        uint256 version,
        bytes32 contentHash,
        address indexed author,
        string authorName,
        string title,
        string body
    );

    constructor(address votes_) {
        require(votes_ != address(0), "zero");
        votes = IVoteSource(votes_);
    }

    /// @notice 把这一版正文绑定到一场还没截止的投票。一个 voteId 只能绑一次。
    /// @param key 同一提案的关联键；修订沿用同一个 key
    /// @param kind 1 破产 2 创业 3 终止 4 借用
    /// @param voteId 对应投票的编号（epoch / requestId）
    function publishAndBind(
        bytes32 key,
        uint8 kind,
        uint256 voteId,
        string calldata authorName,
        string calldata title,
        string calldata body
    ) external {
        require(key != bytes32(0), "key");
        require(kind >= 1 && kind <= 4, "kind");
        require(bytes(authorName).length <= MAX_NAME, "name");
        require(bytes(title).length > 0 && bytes(title).length <= MAX_TITLE, "title");
        require(bytes(body).length > 0 && bytes(body).length <= MAX_BODY, "body");
        require(contentHashOf[kind][voteId] == 0, "bound");

        (address proposer, uint256 deadline) = _proposerAndDeadline(kind, voteId);
        require(proposer != address(0), "none");
        require(msg.sender == proposer, "proposer");
        require(block.timestamp < deadline, "ended");

        bytes32 hash = keccak256(abi.encode(title, body));
        contentHashOf[kind][voteId] = hash;
        uint256 version = ++versionOf[key];
        emit DocumentVersion(key, kind, voteId, version, hash, msg.sender, authorName, title, body);
    }

    function _proposerAndDeadline(uint8 kind, uint256 voteId) internal view returns (address proposer, uint256 deadline) {
        if (kind == 1) {
            (proposer, deadline,,,) = votes.bankruptcyVote();
        } else if (kind == 2) {
            (proposer, deadline,,,) = votes.ventureVote();
        } else if (kind == 3) {
            (proposer,, deadline,,,) = votes.terminateProxyVote();
        } else {
            (proposer,, deadline,,,,) = votes.withdrawRequests(voteId);
        }
    }
}
