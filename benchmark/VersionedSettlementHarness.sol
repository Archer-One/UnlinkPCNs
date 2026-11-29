// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import "./ReceivingChannel.sol";

/// Component test for versioned debit authorization and blinded-balance closure.
/// This is NOT the protocol's complete public-channel/fallback implementation.
/// Debit finalization is bilaterally authorized and completed before close;
/// an honest signing participant checks the range proof off chain. There are no
/// unresolved payments at close. Multi-hop release, recovery and Cash evidence
/// are outside this harness. The original receiving-only gas contract is intact.
/// Retains legacy six-slot close gating; does not validate revised arbitrary-time closing.
contract VersionedSettlementHarness is ReceivingChannel {
    P internal vBase;
    mapping(bytes32 => uint) internal versions;
    mapping(bytes32 => mapping(bytes32 => bool)) public finalizedPayment;
    uint constant HALF_SECP_ORDER =
        0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0;

    struct Debit {
        bytes32 channelId;
        bytes32 paymentId;
        uint predecessorVersion;
        uint nextVersion;
        uint amount;
        P predecessor;
        P successor;
    }

    constructor(P memory d, P memory r, P memory v, H memory g)
        ReceivingChannel(d, r, g)
    {
        vBase = v;
    }

    function finalVersion(bytes32 id) public view override returns (uint) {
        return versions[id];
    }

    function versionTerm(uint version) internal view override returns (P memory) {
        return mul(vBase, version);
    }

    /// Raw ECDSA digest, explicitly scoped to this test, chain, contract,
    /// channel, payment and the entire proposed commitment transition.
    function authorizationDigest(Debit calldata debit) public view returns (bytes32) {
        return keccak256(abi.encode(
            "UnlinkPCN/versioned-settlement-component/v1",
            block.chainid,
            address(this),
            debit
        ));
    }

    function signedBy(bytes32 digest, bytes calldata signature, address signer)
        internal pure returns (bool)
    {
        if (signature.length != 65) return false;
        bytes32 r;
        bytes32 s;
        uint8 v;
        assembly ("memory-safe") {
            r := calldataload(signature.offset)
            s := calldataload(add(signature.offset, 32))
            v := byte(0, calldataload(add(signature.offset, 64)))
        }
        if (uint(s) > HALF_SECP_ORDER || (v != 27 && v != 28)) return false;
        address recovered = ecrecover(digest, v, r, s);
        return recovered != address(0) && recovered == signer;
    }

    function verifyBlindState(P calldata cm, Sig calldata sig, H memory key)
        internal view
    {
        require(sig.s.x != 0 || sig.s.y != 0, "zero signature");
        P memory b = P(1, 2);
        pairs(abi.encode(sig.z, sig.h, neg(b), g2, neg(cm), key));
        pairs(abi.encode(b, sig.h, neg(sig.s), g2));
        pairs(abi.encode(sig.t, sig.h, neg(rBase), key));
    }

    /// Cooperative finalization adapter, not a general version setter.
    /// Neither participant (nor an arbitrary submitter) can advance the version
    /// without both authorizations and authenticated, consistent commitments.
    function finalizeDebit(
        Debit calldata debit,
        Sig calldata predecessorSignature,
        Sig calldata successorSignature,
        bytes calldata userAuthorization,
        bytes calldata relayAuthorization
    ) external {
        Channel storage c = channels[debit.channelId];
        require(c.status == 2, "active before close");
        require(debit.paymentId != 0 &&
            !finalizedPayment[debit.channelId][debit.paymentId], "payment replay");
        require(debit.predecessorVersion == versions[debit.channelId] &&
            debit.nextVersion > debit.predecessorVersion &&
            debit.nextVersion < ORDER, "debit version");
        require(debit.amount > 0 &&
            debit.amount <= c.userDeposit + c.relayDeposit, "debit amount");
        bytes32 digest = authorizationDigest(debit);
        require(signedBy(digest, userAuthorization, c.user) &&
            signedBy(digest, relayAuthorization, c.relay), "authorization");
        verifyBlindState(debit.predecessor, predecessorSignature, c.key);
        verifyBlindState(debit.successor, successorSignature, c.key);
        P memory expected = add(
            add(debit.predecessor, neg(mul(P(1, 2), debit.amount))),
            mul(vBase, debit.nextVersion - debit.predecessorVersion)
        );
        require(expected.x == debit.successor.x &&
            expected.y == debit.successor.y, "debit transition");
        finalizedPayment[debit.channelId][debit.paymentId] = true;
        versions[debit.channelId] = debit.nextVersion;
    }
}
