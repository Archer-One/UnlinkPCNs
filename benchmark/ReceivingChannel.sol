// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

/// Experimental EVM harness restricted to a receiving channel with no debits.
/// It deliberately has no general PCN adjudication entry point. Use test ether only.
contract ReceivingChannel {
    uint constant PRIME =
        21888242871839275222246405745257275088696311157297823662689037894645226208583;
    uint constant ORDER =
        21888242871839275222246405745257275088548364400416034343698204186575808495617;
    uint constant EPOCH = 600;
    uint constant WINDOW = 2 * EPOCH;
    struct P {
        uint x;
        uint y;
    }
    struct H {
        uint xi;
        uint xr;
        uint yi;
        uint yr;
    }
    struct Sig {
        P z;
        P s;
        H h;
        P t;
    }
    struct Channel {
        address payable user;
        address payable relay;
        uint userDeposit;
        uint relayDeposit;
        uint deadline;
        bytes32 consent;
        H key;
        uint status;
        uint closedAt;
        bool claimed;
        uint userBalance;
    }
    mapping(bytes32 => Channel) internal channels;
    P internal dBase;
    P internal rBase;
    H internal g2;
    constructor(P memory d, P memory r, H memory g) {
        dBase = d;
        rBase = r;
        g2 = g;
    }
    function window() internal pure virtual returns (uint) {
        return WINDOW;
    }
    function finalVersion(bytes32) public view virtual returns (uint) {
        return 0;
    }
    function versionTerm(uint) internal view virtual returns (P memory) {
        revert("receiving channel");
    }
    function inSlot(uint slot) internal view virtual {
        require((block.timestamp % EPOCH) / 100 == slot, "slot");
    }
    function open(
        bytes32 id,
        address payable relay,
        uint relayDeposit,
        uint deadline,
        H calldata key,
        bytes32 initialState
    ) external payable {
        inSlot(0);
        Channel storage c = channels[id];
        require(
            c.status == 0 &&
                id != 0 &&
                relay != address(0) &&
                relay != msg.sender &&
                msg.value > 0 &&
                relayDeposit > 0 &&
                deadline >= block.timestamp,
            "open"
        );
        c.user = payable(msg.sender);
        c.relay = relay;
        c.userDeposit = msg.value;
        c.relayDeposit = relayDeposit;
        c.deadline = deadline;
        c.key = key;
        c.consent = keccak256(
            abi.encode(
                block.chainid,
                address(this),
                id,
                c.user,
                relay,
                msg.value,
                relayDeposit,
                deadline,
                key,
                initialState,
                window()
            )
        );
        c.status = 1;
    }
    function approval(bytes32 id) external view returns (bytes32) {
        return channels[id].consent;
    }
    function activate(bytes32 id, bytes32 terms) external payable {
        inSlot(0);
        Channel storage c = channels[id];
        require(
            c.status == 1 &&
                c.relay == msg.sender &&
                msg.value == c.relayDeposit &&
                c.consent == terms &&
                block.timestamp <= c.deadline,
            "activate"
        );
        c.status = 2;
    }
    function refund(bytes32 id) external {
        inSlot(0);
        Channel storage c = channels[id];
        require(c.status == 1 && block.timestamp > c.deadline, "refund");
        c.status = 4;
        pay(c.user, c.userDeposit);
    }
    function request(bytes32 id) external {
        inSlot(5);
        Channel storage c = channels[id];
        require(
            c.status == 2 && (msg.sender == c.user || msg.sender == c.relay),
            "close"
        );
        c.closedAt = block.timestamp;
        c.status = 3;
    }
    function add(P memory a, P memory b) internal view returns (P memory) {
        (bool ok, bytes memory out) = address(6).staticcall(abi.encode(a, b));
        require(ok && out.length == 64, "ecadd");
        return abi.decode(out, (P));
    }
    function mul(P memory a, uint n) internal view returns (P memory) {
        (bool ok, bytes memory out) = address(7).staticcall(abi.encode(a, n));
        require(ok && out.length == 64, "ecmul");
        return abi.decode(out, (P));
    }
    function neg(P memory a) internal pure returns (P memory) {
        require(a.y < PRIME);
        return P(a.x, a.y == 0 ? 0 : PRIME - a.y);
    }
    function pairs(bytes memory input) internal view {
        (bool ok, bytes memory out) = address(8).staticcall(input);
        require(
            ok && out.length == 32 && abi.decode(out, (uint)) == 1,
            "pairing"
        );
    }
    function claim(
        bytes32 id,
        uint balance,
        uint version,
        uint r,
        P calldata cm,
        Sig calldata s
    ) external {
        inSlot(5);
        Channel storage c = channels[id];
        require(
            c.status == 3 &&
                msg.sender == c.user &&
                !c.claimed &&
                block.timestamp <= c.closedAt + window(),
            "claim"
        );
        require(
            balance <= c.userDeposit + c.relayDeposit &&
                version == finalVersion(id) &&
                r < ORDER &&
                (s.s.x != 0 || s.s.y != 0),
            "range/version"
        );
        bytes memory label = bytes("UnlinkPCN/benchmark/v1/domain");
        uint d = uint(
            sha256(
                abi.encodePacked(uint32(label.length), label, uint32(32), id)
            )
        ) % ORDER;
        P memory b = P(1, 2);
        P memory recomputed = add(
            add(mul(b, balance), mul(dBase, d)),
            mul(rBase, r)
        );
        if (version != 0) recomputed = add(recomputed, versionTerm(version));
        require(cm.x == recomputed.x && cm.y == recomputed.y, "opening");
        pairs(abi.encode(s.z, s.h, neg(b), g2, neg(cm), c.key));
        pairs(abi.encode(b, s.h, neg(s.s), g2));
        pairs(abi.encode(s.t, s.h, neg(rBase), c.key));
        c.claimed = true;
        c.userBalance = balance;
    }
    function settle(bytes32 id) external {
        inSlot(5);
        Channel storage c = channels[id];
        require(
            c.status == 3 && block.timestamp > c.closedAt + window(),
            "window"
        );
        c.status = 4;
        uint userAmount = c.claimed ? c.userBalance : 0;
        pay(c.user, userAmount);
        pay(c.relay, c.userDeposit + c.relayDeposit - userAmount);
    }
    function pay(address payable who, uint value) internal {
        if (value > 0) {
            (bool ok, ) = who.call{value: value}("");
            require(ok, "transfer");
        }
    }
}
