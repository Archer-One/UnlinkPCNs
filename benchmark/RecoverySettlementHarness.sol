// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

/// Local EVM adjudication adapter for the native prototype's signed wire format.
/// Every lock, release suffix, final signature, BN254 state and opening is
/// checked here. BP++ range proofs and private admission remain native/off chain.
/// Registration publishes the receiving channel and all route obligations: this
/// adapter is NOT an anonymous deployment or a gas measure of the normal path.
/// Native epochIndex is an agreed Unix initiation time in milliseconds; native
/// relative cutoffs stay in milliseconds. EVM inclusion is block.timestamp*1000.
/// One registered pending operation per channel is supported. This exercises
/// registered serial attempts, not arbitrary histories of unregistered finals.
contract RecoverySettlementHarness {
    uint constant PRIME = 21888242871839275222246405745257275088696311157297823662689037894645226208583;
    uint constant ORDER = 21888242871839275222246405745257275088548364400416034343698204186575808495617;
    uint constant HALF_SECP_ORDER = 0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0;
    struct P { uint x; uint y; }
    struct H { uint xi; uint xr; uint yi; uint yr; }
    struct Sig { P z; P s; H h; P t; }
    struct Channel {
        uint8 kind; // 1: blind user--relay; 2: public relay--relay
        uint8 status; // 0: unused; 1: provisional; 2: active; 3: closing; 4: retired
        address payable user;
        address payable relay;
        uint userDeposit;
        uint relayDeposit;
        uint openingDeadline;
        bytes32 consent;
        H key;
        uint activeAt;
        uint closeAt;
        address closeInitiator;
        bytes32 pending;
        uint pendingEdge;
        uint version;
        uint allocated;
        uint leftBalance;
        uint rightBalance;
    }
    struct Payment {
        bool registered;
        bool finalized;
        bool expired;
        bool synced;
        bool cashed;
        bool prepExpired;
        bytes32 sourceId;
        bytes32 targetId;
        uint origin;
        uint version;
        uint attempt;
        uint amount;
        uint prepDeadline;
        uint edgeCount;
        bytes lockWire;
        bytes context;
        bytes prepared;
        bytes candidate;
        address[] route;
        uint[] cuts;
        bytes message;
        bytes[] suffix;
    }
    struct Edge {
        bytes32 id;
        bool reserved;
        bool satisfied;
        bool expired;
        bytes message;
        bytes[] suffix;
    }
    struct Claim { bool present; uint balance; }
    mapping(bytes32 => Channel) internal channels;
    mapping(bytes32 => Payment) internal payments;
    mapping(bytes32 => mapping(uint => Edge)) internal edges;
    mapping(bytes32 => mapping(uint => Claim)) internal claims;
    mapping(bytes32 => bool) internal usedSessions;
    mapping(bytes32 => bool) internal usedEdgeObligations;
    P internal dBase;
    P internal rBase;
    P internal vBase;
    H internal g2;
    uint public immutable lifetimeMs;
    uint public immutable syncMs;
    uint public immutable channelMs;
    uint public immutable responseMs;
    bool internal paying;

    event PaymentRegistered(bytes32 indexed paymentId, bytes32 indexed sourceId, bytes32 targetId, uint attempt);
    event Closed(bytes32 indexed channelId, address initiator, uint closeAt);
    event Finalized(bytes32 indexed paymentId, uint version);
    event CashAccepted(bytes32 indexed paymentId);
    event Settled(bytes32 indexed channelId, uint userAmount, uint relayAmount);

    constructor(P memory d, P memory r, P memory v, H memory g,
        uint lifetime, uint synchronization, uint inclusion, uint response)
    {
        require(lifetime > 0 && inclusion > 0 &&
            response > lifetime + synchronization + 2 * inclusion, "response bounds");
        dBase = d; rBase = r; vBase = v; g2 = g;
        lifetimeMs = lifetime; syncMs = synchronization;
        channelMs = inclusion; responseMs = response;
    }

    function nowMs() public view returns (uint) { return block.timestamp * 1000; }
    function finalVersion(bytes32 id) external view returns (uint) { return channels[id].version; }
    function approval(bytes32 id) external view returns (bytes32) { return channels[id].consent; }

    function open(bytes32 id, address payable peer, uint peerDeposit,
        uint openingDeadlineMs, H calldata key, bytes32 initialStateHash, bool blind)
        external payable
    {
        Channel storage c = channels[id];
        require(c.status == 0 && id != 0 && peer != address(0) && peer != msg.sender &&
            msg.value > 0 && peerDeposit > 0 && openingDeadlineMs >= nowMs(), "open");
        // Small integer collateral is sufficient for the functional gas harness.
        require(msg.value + peerDeposit < ORDER, "collateral range");
        c.kind = blind ? 1 : 2; c.status = 1;
        c.user = payable(msg.sender); c.relay = peer;
        c.userDeposit = msg.value; c.relayDeposit = peerDeposit;
        c.leftBalance = msg.value; c.rightBalance = peerDeposit;
        c.openingDeadline = openingDeadlineMs; c.key = key;
        c.consent = keccak256(abi.encode(block.chainid, address(this), id, c.user,
            peer, msg.value, peerDeposit, openingDeadlineMs, key, initialStateHash,
            blind, lifetimeMs, syncMs, channelMs, responseMs));
    }

    function activate(bytes32 id, bytes32 terms) external payable {
        Channel storage c = channels[id];
        require(c.status == 1 && msg.sender == c.relay && msg.value == c.relayDeposit &&
            terms == c.consent && nowMs() <= c.openingDeadline, "activate");
        c.activeAt = nowMs(); c.status = 2;
    }

    function refund(bytes32 id) external {
        Channel storage c = channels[id];
        require(c.status == 1 && nowMs() > c.openingDeadline, "refund");
        c.status = 4; pay(c.user, c.userDeposit);
    }

    function requestClose(bytes32 id) external {
        Channel storage c = channels[id];
        require((c.status == 2 || c.status == 3) &&
            (msg.sender == c.user || msg.sender == c.relay), "close");
        startClose(id, msg.sender);
    }

    function startClose(bytes32 id, address initiator) internal {
        Channel storage c = channels[id];
        if (c.status == 2) {
            c.status = 3; c.closeAt = nowMs(); c.closeInitiator = initiator;
            emit Closed(id, initiator, c.closeAt);
        }
    }

    function eligible(Channel storage c, uint origin) internal view {
        require((c.status == 2 || c.status == 3) && c.activeAt <= origin &&
            origin <= nowMs(), "inactive at origin");
        require(c.status != 3 || (origin <= c.closeAt &&
            nowMs() <= c.closeAt + responseMs), "post-close origin/window");
    }

    /// Explicit adapter consent: publishing the native lock's target channel
    /// requires both target endpoints, and binds the original preparation horizon.
    function prepareDigest(bytes32 targetId, bytes32 lockHash, uint prepDeadlineMs)
        public view returns (bytes32)
    {
        return keccak256(abi.encode("UnlinkPCN/recovery-adapter/prepare/v1",
            block.chainid, address(this), targetId, lockHash, prepDeadlineMs));
    }

    function registerPayment(bytes calldata nativeLock, bytes calldata userLockSig,
        bytes calldata relayLockSig, bytes32 targetId, uint prepDeadlineMs,
        bytes calldata userPrepareSig, bytes calldata relayPrepareSig)
        external returns (bytes32 id)
    {
        id = keccak256(nativeLock);
        Payment storage p = payments[id];
        require(!p.registered, "payment replay");
        bytes[] memory lock = unpack(nativeLock);
        require(lock.length == 8, "lock fields");
        bytes32 sourceId = bytes32(number(lock[0], 32));
        Channel storage source = channels[sourceId];
        Channel storage target = channels[targetId];
        require(sourceId != targetId && source.kind == 1 && target.kind == 1, "blind channels");
        require(source.pending == 0 && target.pending == 0, "channel pending");
        p.sourceId = sourceId; p.targetId = targetId;
        p.version = number(lock[1], 8); p.attempt = number(lock[2], 8);
        p.amount = number(lock[3], 8); p.context = lock[4];
        p.prepared = unpackContext(p, lock[4]);
        eligible(source, p.origin); eligible(target, p.origin);
        require(p.version == source.version && p.attempt == source.allocated + 1 &&
            p.attempt < ORDER, "attempt version");
        require(p.amount > 0 && p.amount <= source.userDeposit + source.relayDeposit &&
            p.amount <= target.userDeposit + target.relayDeposit, "amount");
        require(p.route[0] == source.user && p.route[1] == source.relay &&
            p.route[p.route.length - 1] == target.relay, "route endpoints");
        for (uint i; i < p.route.length; ++i) require(p.route[i] != target.user, "payee in route");
        require(number(lock[7], 8) == p.cuts[0] && nowMs() < p.origin + p.cuts[0], "lock cutoff");
        require(prepDeadlineMs > p.origin + p.cuts[0] + syncMs &&
            prepDeadlineMs <= p.origin + lifetimeMs, "preparation horizon");
        p.prepDeadline = prepDeadlineMs;
        require(nativeSigned(source.user, "payer-lock", nativeLock, userLockSig) &&
            nativeSigned(source.relay, "payer-lock", nativeLock, relayLockSig), "payer authorization");
        bytes32 preparation = prepareDigest(targetId, id, prepDeadlineMs);
        require(signedBy(preparation, userPrepareSig, target.user) &&
            signedBy(preparation, relayPrepareSig, target.relay), "prepare authorization");
        P memory beforeCm = verifyWireState(lock[5], source.key);
        P memory afterCm = verifyWireState(lock[6], source.key);
        P memory expected = add(add(beforeCm, neg(mul(P(1, 2), p.amount))),
            mul(vBase, p.attempt - p.version));
        require(equal(afterCm, expected), "debit transition");
        verifyWireState(p.prepared, target.key);
        p.candidate = lock[6]; p.lockWire = nativeLock; p.registered = true;
        source.allocated = p.attempt; source.pending = id; target.pending = id;
        emit PaymentRegistered(id, sourceId, targetId, p.attempt);
    }

    function unpackContext(Payment storage p, bytes memory context) internal returns (bytes memory) {
        bytes[] memory ctx = unpack(context);
        require(ctx.length == 7 && ctx[1].length == 32 && ctx[2].length == 32, "context fields");
        bytes32 session = keccak256(abi.encode(p.sourceId, ctx[1], ctx[2]));
        require(!usedSessions[session], "session replay");
        usedSessions[session] = true;
        p.origin = number(ctx[0], 8);
        require(number(ctx[4], 8) == p.amount, "context amount");
        bytes[] memory route = unpack(ctx[3]);
        bytes[] memory cuts = unpack(ctx[5]);
        require(route.length >= 2 && route.length <= 13 && cuts.length == route.length, "route length");
        for (uint i; i < route.length; ++i) {
            address who = address(uint160(number(route[i], 20)));
            require(who != address(0), "zero route identity");
            for (uint j; j < i; ++j) require(p.route[j] != who, "route cycle");
            p.route.push(who);
            uint cutoff = number(cuts[i], 8);
            require(cutoff > 0 && cutoff <= lifetimeMs, "cutoff horizon");
            if (i > 0) require(cutoff + channelMs < p.cuts[i - 1], "cutoff order");
            p.cuts.push(cutoff);
        }
        return ctx[6];
    }

    function registerEdge(bytes32 id, uint index, bytes calldata obligation,
        bytes calldata leftSig, bytes calldata rightSig) external
    {
        Payment storage p = payments[id];
        require(p.registered && !p.finalized && !p.expired &&
            index == p.edgeCount + 1 && index < p.route.length - 1, "edge order");
        require(nowMs() <= p.origin + p.cuts[index + 1], "edge cutoff");
        bytes[] memory parts = unpack(obligation);
        require(parts.length == 6, "edge fields");
        bytes32 edgeId = bytes32(number(parts[0], 32));
        Channel storage c = channels[edgeId];
        eligible(c, p.origin);
        require(c.kind == 2 && c.pending == 0 && c.user == p.route[index] &&
            c.relay == p.route[index + 1] && c.leftBalance >= p.amount, "edge collateral");
        require(keccak256(parts[1]) == keccak256(p.context) &&
            address(uint160(number(parts[2], 20))) == c.user &&
            address(uint160(number(parts[3], 20))) == c.relay &&
            number(parts[4], 8) == p.amount && number(parts[5], 8) == index + 1, "edge binding");
        require(nativeSigned(c.user, "edge-lock", obligation, leftSig) &&
            nativeSigned(c.relay, "edge-lock", obligation, rightSig), "edge authorization");
        // The native edge obligation binds its context but not the source
        // channel ID. Keep its authorization single-use across source channels,
        // including after expiry, rather than only within one Payment record.
        bytes32 obligationId = keccak256(obligation);
        require(!usedEdgeObligations[obligationId], "edge obligation replay");
        usedEdgeObligations[obligationId] = true;
        Edge storage edge = edges[id][index];
        edge.id = edgeId; edge.reserved = true;
        c.pending = id; c.pendingEdge = index; ++p.edgeCount;
    }

    function verifyRelease(Payment storage p, bytes memory message,
        bytes[] memory suffix, uint first) internal view
    {
        require(p.registered && p.edgeCount == p.route.length - 2, "route not reserved");
        bytes[] memory parts = unpack(message);
        require(parts.length == 2 && keccak256(parts[0]) == keccak256(p.context), "release context");
        P memory beforeCm = verifyWireState(p.prepared, channels[p.targetId].key);
        P memory afterCm = verifyWireState(parts[1], channels[p.targetId].key);
        require(equal(afterCm, add(beforeCm, mul(P(1, 2), p.amount))), "terminal transition");
        require(first >= 1 && first < p.route.length && suffix.length == p.route.length - first,
            "release suffix");
        for (uint i = first; i < p.route.length; ++i)
            require(nativeSigned(p.route[i], "release", message, suffix[i - first]), "release signature");
    }

    function exerciseEdge(bytes32 id, uint index, bytes calldata message,
        bytes[] calldata suffix) external
    {
        Payment storage p = payments[id];
        Edge storage edge = edges[id][index];
        require(edge.reserved && !edge.satisfied && !edge.expired, "edge resolved");
        require(nowMs() <= p.origin + p.cuts[index + 1], "late edge evidence");
        verifyRelease(p, message, suffix, index + 1);
        Channel storage c = channels[edge.id];
        eligible(c, p.origin);
        require(c.pending == id && c.pendingEdge == index, "edge reservation");
        edge.satisfied = true; edge.message = message; edge.suffix = suffix;
        c.leftBalance -= p.amount; c.rightBalance += p.amount; c.pending = 0;
        // The authenticated claimant is the downstream endpoint, irrespective
        // of which relayer submits its evidence transaction.
        startClose(edge.id, c.relay);
    }

    function recoverEdge(bytes32 id, uint index) external view returns (bytes memory message, bytes[] memory suffix) {
        Edge storage e = edges[id][index];
        require(e.satisfied, "no edge evidence");
        return (e.message, e.suffix);
    }

    function exercisePayer(bytes32 id, bytes calldata message, bytes[] calldata suffix) external {
        Payment storage p = payments[id];
        require(p.registered && !p.finalized && !p.expired, "payer resolved");
        require(nowMs() <= p.origin + p.cuts[0], "late payer evidence");
        verifyRelease(p, message, suffix, 1);
        finalize(id, p, message, suffix);
        startClose(p.sourceId, channels[p.sourceId].relay);
    }

    function submitFinal(bytes32 id, bytes calldata message, bytes[] calldata suffix,
        bytes calldata userFinal, bytes calldata relayFinal) external
    {
        Payment storage p = payments[id];
        require(p.registered && !p.finalized, "payer resolved");
        verifyRelease(p, message, suffix, 1);
        bytes memory fin = concat4(abi.encodePacked(sha256(p.lockWire)),
            abi.encodePacked(uint64(p.attempt)), message, pack(suffix));
        Channel storage c = channels[p.sourceId];
        require(nativeSigned(c.user, "final", fin, userFinal) &&
            nativeSigned(c.relay, "final", fin, relayFinal), "final authorization");
        // A genuinely jointly signed final can be submitted after T0. This
        // branch does not invent or trust an off-chain signing timestamp.
        finalize(id, p, message, suffix);
    }

    function finalize(bytes32 id, Payment storage p, bytes memory message, bytes[] memory suffix) internal {
        Channel storage c = channels[p.sourceId];
        eligible(c, p.origin);
        if (p.attempt > c.version) {
            require(p.version == c.version, "final predecessor version");
            c.version = p.attempt;
        }
        p.finalized = true; p.message = message; p.suffix = suffix;
        emit Finalized(id, p.attempt);
    }

    function recoverPayer(bytes32 id) external view returns (bytes memory message, bytes[] memory suffix) {
        Payment storage p = payments[id]; require(p.finalized, "no payer evidence");
        return (p.message, p.suffix);
    }

    function syncPayer(bytes32 id) external {
        Payment storage p = payments[id];
        Channel storage c = channels[p.sourceId];
        require(p.finalized && !p.synced && msg.sender == c.user && c.status != 4, "payer sync");
        p.synced = true;
        if (c.pending == id) c.pending = 0;
    }

    function cash(bytes32 id) external {
        Payment storage p = payments[id]; Channel storage c = channels[p.targetId];
        require(p.finalized && !p.cashed && !p.prepExpired &&
            c.pending == id && msg.sender == c.user && nowMs() < p.prepDeadline, "cash");
        eligible(c, p.origin);
        // The cached evidence was natively checked during finalization; expose
        // and accept it once. No new signature or balance setter is introduced.
        p.cashed = true; c.pending = 0; emit CashAccepted(id);
    }

    function expirePayer(bytes32 id) external {
        Payment storage p = payments[id];
        require(p.registered && !p.finalized && !p.expired && nowMs() > p.origin + p.cuts[0], "payer expiry");
        p.expired = true;
        if (channels[p.sourceId].pending == id) channels[p.sourceId].pending = 0;
    }

    function expireEdge(bytes32 id, uint index) external {
        Payment storage p = payments[id]; Edge storage e = edges[id][index];
        require(e.reserved && !e.satisfied && !e.expired && nowMs() > p.origin + p.cuts[index + 1], "edge expiry");
        e.expired = true;
        if (channels[e.id].pending == id) channels[e.id].pending = 0;
    }

    function expirePreparation(bytes32 id) external {
        Payment storage p = payments[id];
        require(p.registered && !p.cashed && !p.prepExpired && nowMs() >= p.prepDeadline, "preparation expiry");
        p.prepExpired = true;
        if (channels[p.targetId].pending == id) channels[p.targetId].pending = 0;
    }

    function claim(bytes32 id, uint balance, uint version, uint opening, P calldata cm, Sig calldata signature) external {
        Channel storage c = channels[id];
        require(c.kind == 1 && c.status == 3 && msg.sender == c.user &&
            nowMs() >= c.closeAt + lifetimeMs + syncMs + channelMs &&
            nowMs() <= c.closeAt + responseMs && c.pending == 0, "claim window/pending");
        require(version == c.version && !claims[id][version].present &&
            balance <= c.userDeposit + c.relayDeposit && opening < ORDER, "claim version/range");
        bytes memory label = bytes("UnlinkPCN/benchmark/v1/domain");
        uint domain = uint(sha256(abi.encodePacked(uint32(label.length), label, uint32(32), id))) % ORDER;
        P memory expected = add(add(mul(P(1, 2), balance), mul(dBase, domain)),
            add(mul(vBase, version), mul(rBase, opening)));
        require(equal(cm, expected), "opening");
        verifyBlindState(cm, signature, c.key);
        claims[id][version] = Claim(true, balance);
    }

    function settle(bytes32 id) external {
        Channel storage c = channels[id];
        require(!paying && c.status == 3 && nowMs() > c.closeAt + responseMs, "settlement window");
        // The agreed response exceeds every eligible original horizon. Missing
        // local synchronization cannot lock escrow forever when a user vanishes.
        if (c.pending != 0) {
            Payment storage p = payments[c.pending];
            require(nowMs() > p.origin + lifetimeMs, "pending horizon");
            c.pending = 0;
        }
        uint left = c.kind == 2 ? c.leftBalance :
            (claims[id][c.version].present ? claims[id][c.version].balance : 0);
        uint right = c.userDeposit + c.relayDeposit - left;
        c.status = 4; paying = true;
        pay(c.user, left); pay(c.relay, right);
        paying = false; emit Settled(id, left, right);
    }

    function channelInfo(bytes32 id) external view returns (
        uint8 kind, uint8 status, address user, address relay, uint activeAt,
        uint closeAt, address closeInitiator, bytes32 pending, uint version,
        uint allocated, uint leftBalance, uint rightBalance, uint drainAt, uint responseDeadline)
    {
        Channel storage c = channels[id];
        return (c.kind, c.status, c.user, c.relay, c.activeAt, c.closeAt,
            c.closeInitiator, c.pending, c.version, c.allocated, c.leftBalance,
            c.rightBalance, c.closeAt == 0 ? 0 : c.closeAt + lifetimeMs + syncMs + channelMs,
            c.closeAt == 0 ? 0 : c.closeAt + responseMs);
    }

    function paymentInfo(bytes32 id) external view returns (
        bytes32 sourceId, bytes32 targetId, uint origin, uint version, uint attempt,
        uint amount, uint releaseDeadline, uint prepDeadline, bool finalized,
        bool expired, bool synced, bool cashed, bool prepExpired, uint edgeCount)
    {
        Payment storage p = payments[id];
        return (p.sourceId, p.targetId, p.origin, p.version, p.attempt, p.amount,
            p.registered ? p.origin + p.cuts[0] : 0, p.prepDeadline,
            p.finalized, p.expired, p.synced, p.cashed, p.prepExpired, p.edgeCount);
    }

    function edgeInfo(bytes32 id, uint index) external view returns (
        bytes32 edgeId, bool reserved, bool satisfied, bool expired, uint deadline)
    {
        Edge storage e = edges[id][index];
        return (e.id, e.reserved, e.satisfied, e.expired,
            e.reserved ? payments[id].origin + payments[id].cuts[index + 1] : 0);
    }

    function add(P memory a, P memory b) internal view returns (P memory) {
        (bool ok, bytes memory out) = address(6).staticcall(abi.encode(a, b));
        require(ok && out.length == 64, "ecadd"); return abi.decode(out, (P));
    }
    function mul(P memory a, uint n) internal view returns (P memory) {
        (bool ok, bytes memory out) = address(7).staticcall(abi.encode(a, n));
        require(ok && out.length == 64, "ecmul"); return abi.decode(out, (P));
    }
    function neg(P memory a) internal pure returns (P memory) {
        require(a.y < PRIME, "point range"); return P(a.x, a.y == 0 ? 0 : PRIME - a.y);
    }
    function equal(P memory a, P memory b) internal pure returns (bool) { return a.x == b.x && a.y == b.y; }
    function pairs(bytes memory input) internal view {
        (bool ok, bytes memory out) = address(8).staticcall(input);
        require(ok && out.length == 32 && abi.decode(out, (uint)) == 1, "pairing");
    }
    function verifyBlindState(P memory cm, Sig memory s, H memory key) internal view {
        require(s.s.x != 0 || s.s.y != 0, "zero signature");
        P memory b = P(1, 2);
        pairs(abi.encode(s.z, s.h, neg(b), g2, neg(cm), key));
        pairs(abi.encode(b, s.h, neg(s.s), g2));
        pairs(abi.encode(s.t, s.h, neg(rBase), key));
    }
    function verifyWireState(bytes memory wire, H memory key) internal view returns (P memory cm) {
        bytes[] memory parts = unpack(wire);
        require(parts.length == 5 && parts[3].length == 128, "state fields");
        cm = point(parts[0]); bytes memory h = parts[3];
        // Native G2 serialization is c0,c1 for each coordinate; EVM is c1,c0.
        H memory hh = H(word(h, 32), word(h, 0), word(h, 96), word(h, 64));
        Sig memory s = Sig(point(parts[1]), point(parts[2]), hh, point(parts[4]));
        verifyBlindState(cm, s, key);
    }
    function nativeSigned(address signer, string memory tag, bytes memory message, bytes memory signature)
        internal pure returns (bool)
    {
        bytes memory label = abi.encodePacked("UnlinkPCN/benchmark/v1/", tag);
        return signedBy(keccak256(abi.encodePacked(uint32(label.length), label,
            uint32(message.length), message)), signature, signer);
    }
    function signedBy(bytes32 digest, bytes memory signature, address signer) internal pure returns (bool) {
        if (signature.length != 65) return false;
        bytes32 r; bytes32 s; uint8 v;
        assembly ("memory-safe") {
            r := mload(add(signature, 32))
            s := mload(add(signature, 64))
            v := byte(0, mload(add(signature, 96)))
        }
        if (uint(s) > HALF_SECP_ORDER || (v != 27 && v != 28)) return false;
        address found = ecrecover(digest, v, r, s);
        return found != address(0) && found == signer;
    }
    function point(bytes memory data) internal pure returns (P memory) {
        require(data.length == 64, "point bytes"); return P(word(data, 0), word(data, 32));
    }
    function word(bytes memory data, uint offset) internal pure returns (uint value) {
        require(offset + 32 <= data.length, "word bytes");
        assembly ("memory-safe") { value := mload(add(add(data, 32), offset)) }
    }
    function number(bytes memory data, uint length) internal pure returns (uint value) {
        require(data.length == length && length > 0 && length <= 32, "integer bytes");
        assembly ("memory-safe") { value := mload(add(data, 32)) }
        return value >> ((32 - length) * 8);
    }
    function unpack(bytes memory data) internal pure returns (bytes[] memory parts) {
        uint count; uint offset;
        while (offset < data.length) {
            require(offset + 4 <= data.length, "pack length");
            uint size;
            assembly ("memory-safe") { size := shr(224, mload(add(add(data, 32), offset))) }
            offset += 4 + size; require(offset <= data.length, "pack bounds"); ++count;
        }
        parts = new bytes[](count); offset = 0;
        for (uint i; i < count; ++i) {
            uint size;
            assembly ("memory-safe") { size := shr(224, mload(add(add(data, 32), offset))) }
            offset += 4; bytes memory item = new bytes(size);
            for (uint j; j < size; j += 32) {
                assembly ("memory-safe") {
                    mstore(add(add(item, 32), j), mload(add(add(add(data, 32), offset), j)))
                }
            }
            parts[i] = item; offset += size;
        }
    }
    function pack(bytes[] memory parts) internal pure returns (bytes memory out) {
        for (uint i; i < parts.length; ++i)
            out = abi.encodePacked(out, uint32(parts[i].length), parts[i]);
    }
    function concat4(bytes memory a, bytes memory b, bytes memory c, bytes memory d)
        internal pure returns (bytes memory)
    {
        return abi.encodePacked(uint32(a.length), a, uint32(b.length), b,
            uint32(c.length), c, uint32(d.length), d);
    }
    function pay(address payable recipient, uint value) internal {
        if (value != 0) { (bool ok, ) = recipient.call{value: value}(""); require(ok, "transfer"); }
    }
}
