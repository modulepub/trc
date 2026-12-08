// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IGCShare {
    function balanceOf(address account) external view returns (uint256);
}

interface IGCExchangePositions {
    function positions(uint256 positionId)
        external
        view
        returns (
            address owner,
            uint256 amount,
            uint256 lockStart,
            uint256 unlockTime,
            uint256 unstakeAt,
            bool active,
            bool guarantorLock,
            uint256 guarantorSince,
            uint256 guarantorUntil,
            uint256 projectId
        );
}

/// @notice 社区项目目录。定向投资只登记「这笔质押选了哪个项目」。
/// 质押额度、分红票权仍由兑换合约按全局规则计算，这里不划转 USDT。
/// 服务公司 / 担保公司名称在部署时写死，没有任何改名入口。
contract GCProjectCatalog {
    uint256 public constant ONE = 1e6;

    address public proxy;
    address public immutable exchange;
    IGCShare public immutable gcShare;

    /// @notice 服务公司名称（部署时确定，不可修改）
    string public proxyName;
    /// @notice 担保公司名称（部署时确定，不可修改）
    string public guarantorName;

    struct Project {
        string code;
        string name;
        string summary;
        string industry;
        bool active;
        address creator;
    }

    Project[] private _projects;
    mapping(bytes32 => uint256) public idByCode;
    mapping(uint256 => uint256) public stakeProject;
    mapping(uint256 => mapping(uint8 => string)) private _localeNames;
    mapping(uint256 => mapping(uint8 => string)) private _localeSummaries;
    mapping(uint256 => mapping(uint8 => string)) private _localeIndustries;
    mapping(uint256 => mapping(uint8 => string)) private _localeBodies;

    /// @dev 与前端语言顺序一致：0 英语、1 繁体、2 简体、3 德语、4 法语、5 日语。简体同时写入 projectAt。
    uint8 public constant LOCALE_COUNT = 6;
    uint8 internal constant LOCALE_ZH_HANS = 2;

    event ProjectPublished(uint256 indexed id, string code, string name, string industry, address indexed creator);
    event StakeBound(address indexed user, uint256 indexed positionId, uint256 indexed projectId);

    constructor(
        address exchange_,
        address proxy_,
        address gc_,
        string memory proxyName_,
        string memory guarantorName_
    ) {
        require(exchange_ != address(0) && proxy_ != address(0) && gc_ != address(0), "zero");
        require(bytes(proxyName_).length > 0 && bytes(proxyName_).length <= 120, "proxy name");
        require(bytes(guarantorName_).length > 0 && bytes(guarantorName_).length <= 120, "guarantor name");
        exchange = exchange_;
        proxy = proxy_;
        gcShare = IGCShare(gc_);
        proxyName = proxyName_;
        guarantorName = guarantorName_;
    }

    /// @dev 目录上的服务公司地址在部署时确定，不能再改
    function setProxy(address) external pure {
        revert("fixed");
    }

    function projectCount() external view returns (uint256) {
        return _projects.length;
    }

    function projectAt(uint256 id)
        external
        view
        returns (string memory code, string memory name, string memory summary, string memory industry, bool active)
    {
        Project storage p = _projects[_index(id)];
        return (p.code, p.name, p.summary, p.industry, p.active);
    }

    /// @notice 某一语言的名称、摘要、行业和 Markdown 正文。
    function localeAt(uint256 id, uint8 locale)
        external
        view
        returns (string memory name, string memory summary, string memory industry, string memory body)
    {
        _index(id);
        require(locale < LOCALE_COUNT, "locale");
        return (_localeNames[id][locale], _localeSummaries[id][locale], _localeIndustries[id][locale], _localeBodies[id][locale]);
    }

    /// @dev 六种语言的名称、摘要、行业和正文都必填。编码由调用方生成，页面不要求填写。
    function publish(
        string calldata code,
        string[] calldata names,
        string[] calldata summaries,
        string[] calldata industries,
        string[] calldata bodies
    ) external returns (uint256 id) {
        require(msg.sender == proxy || gcShare.balanceOf(msg.sender) >= ONE, "gcc");
        require(bytes(code).length > 0 && bytes(code).length <= 64, "code");
        _requireLocales(names, summaries, industries, bodies);
        bytes32 key = keccak256(bytes(code));
        uint256 existing = idByCode[key];
        if (existing != 0) {
            Project storage current = _projects[existing - 1];
            require(msg.sender == current.creator || msg.sender == proxy, "owner");
            _writeLocales(existing, current, names, summaries, industries, bodies);
            emit ProjectPublished(existing, code, current.name, current.industry, current.creator);
            return existing;
        }
        _projects.push(Project({
            code: code,
            name: "",
            summary: "",
            industry: "",
            active: true,
            creator: msg.sender
        }));
        id = _projects.length;
        idByCode[key] = id;
        _writeLocales(id, _projects[id - 1], names, summaries, industries, bodies);
        emit ProjectPublished(id, code, names[LOCALE_ZH_HANS], industries[LOCALE_ZH_HANS], msg.sender);
    }

    function _requireLocales(
        string[] calldata names,
        string[] calldata summaries,
        string[] calldata industries,
        string[] calldata bodies
    ) internal pure {
        require(
            names.length == LOCALE_COUNT
                && summaries.length == LOCALE_COUNT
                && industries.length == LOCALE_COUNT
                && bodies.length == LOCALE_COUNT,
            "locales"
        );
        for (uint8 i = 0; i < LOCALE_COUNT; i++) {
            require(bytes(names[i]).length > 0 && bytes(names[i]).length <= 120, "name");
            require(bytes(summaries[i]).length > 0 && bytes(summaries[i]).length <= 360, "summary");
            require(bytes(industries[i]).length > 0 && bytes(industries[i]).length <= 40, "industry");
            require(bytes(bodies[i]).length > 0 && bytes(bodies[i]).length <= 4000, "body");
        }
    }

    function _writeLocales(
        uint256 id,
        Project storage current,
        string[] calldata names,
        string[] calldata summaries,
        string[] calldata industries,
        string[] calldata bodies
    ) internal {
        for (uint8 i = 0; i < LOCALE_COUNT; i++) {
            _localeNames[id][i] = names[i];
            _localeSummaries[id][i] = summaries[i];
            _localeIndustries[id][i] = industries[i];
            _localeBodies[id][i] = bodies[i];
        }
        current.name = names[LOCALE_ZH_HANS];
        current.summary = summaries[LOCALE_ZH_HANS];
        current.industry = industries[LOCALE_ZH_HANS];
        current.active = true;
    }

    /// @dev 只有该仓位的持有人能登记或改选定向投资项目。仓位必须仍在押。
    function bindStake(uint256 positionId, uint256 projectId) external {
        Project storage project = _projects[_index(projectId)];
        require(project.active, "inactive");
        (address owner,,,,, bool active,,,,) = IGCExchangePositions(exchange).positions(positionId);
        require(active && owner == msg.sender, "owner");
        stakeProject[positionId] = projectId;
        emit StakeBound(msg.sender, positionId, projectId);
    }

    function _index(uint256 id) internal view returns (uint256) {
        require(id >= 1 && id <= _projects.length, "project");
        return id - 1;
    }
}
