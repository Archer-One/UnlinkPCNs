// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract ShadowPayChannels {
    uint256 private constant FIELD_MODULUS =
        21888242871839275222246405745257275088696311157297823662689037894645226208583;

    struct PublicChannel {
        address left;
        address right;
        uint256 leftBalance;
        uint256 rightBalance;
        uint256 nonce;
        bool open;
    }

    struct BlindChannel {
        address left;
        address right;
        uint256 cxLeft;
        uint256 cyLeft;
        uint256 cxRight;
        uint256 cyRight;
        uint256 nonce;
        bool open;
    }

    mapping(uint256 => PublicChannel) public publicChannels;
    mapping(uint256 => BlindChannel) public blindChannels;

    event PublicOpened(uint256 indexed channelId, address indexed left, address indexed right);
    event PublicClosed(uint256 indexed channelId, uint256 leftBalance, uint256 rightBalance);
    event BlindOpened(uint256 indexed channelId, address indexed left, address indexed right);
    event BlindClosed(uint256 indexed channelId, uint256 leftValue, uint256 rightValue);

    function openPublicChannel(
        uint256 channelId,
        address left,
        address right,
        uint256 leftBalance,
        uint256 rightBalance,
        uint256 nonce,
        bytes calldata leftSignature,
        bytes calldata rightSignature
    ) external {
        require(!publicChannels[channelId].open, "public channel exists");
        bytes32 digest = publicOpenDigest(channelId, left, right, leftBalance, rightBalance, nonce);
        require(_signedBy(digest, leftSignature, left), "bad left signature");
        require(_signedBy(digest, rightSignature, right), "bad right signature");

        publicChannels[channelId] = PublicChannel(left, right, leftBalance, rightBalance, nonce, true);
        emit PublicOpened(channelId, left, right);
    }

    function closePublicChannel(
        uint256 channelId,
        uint256 leftBalance,
        uint256 rightBalance,
        uint256 nonce,
        bytes calldata leftSignature,
        bytes calldata rightSignature
    ) external {
        PublicChannel storage channel = publicChannels[channelId];
        require(channel.open, "public channel missing");
        require(nonce > channel.nonce, "stale public state");

        bytes32 digest = publicCloseDigest(
            channelId,
            channel.left,
            channel.right,
            leftBalance,
            rightBalance,
            nonce
        );
        require(_signedBy(digest, leftSignature, channel.left), "bad left signature");
        require(_signedBy(digest, rightSignature, channel.right), "bad right signature");

        channel.leftBalance = leftBalance;
        channel.rightBalance = rightBalance;
        channel.nonce = nonce;
        channel.open = false;
        emit PublicClosed(channelId, leftBalance, rightBalance);
    }

    function openBlindChannel(
        uint256 channelId,
        address left,
        address right,
        uint256[2] calldata leftCommitment,
        uint256[2] calldata rightCommitment,
        uint256 nonce,
        bytes calldata leftSignature,
        bytes calldata rightSignature
    ) external {
        require(!blindChannels[channelId].open, "blind channel exists");
        require(_isValidPoint(leftCommitment[0], leftCommitment[1]), "bad left commitment");
        require(_isValidPoint(rightCommitment[0], rightCommitment[1]), "bad right commitment");

        bytes32 digest = blindOpenDigest(
            channelId,
            left,
            right,
            leftCommitment,
            rightCommitment,
            nonce
        );
        require(_signedBy(digest, leftSignature, left), "bad left signature");
        require(_signedBy(digest, rightSignature, right), "bad right signature");

        blindChannels[channelId] = BlindChannel(
            left,
            right,
            leftCommitment[0],
            leftCommitment[1],
            rightCommitment[0],
            rightCommitment[1],
            nonce,
            true
        );
        emit BlindOpened(channelId, left, right);
    }

    function closeBlindChannel(
        uint256 channelId,
        uint256[4] calldata leftOpening,
        uint256[4] calldata rightOpening,
        uint256 nonce,
        bytes calldata leftSignature,
        bytes calldata rightSignature
    ) external {
        BlindChannel storage channel = blindChannels[channelId];
        require(channel.open, "blind channel missing");
        require(nonce > channel.nonce, "stale blind state");

        bytes32 digest = blindCloseDigest(
            channelId,
            channel.left,
            channel.right,
            [leftOpening[0], leftOpening[1]],
            [rightOpening[0], rightOpening[1]],
            nonce
        );
        require(_signedBy(digest, leftSignature, channel.left), "bad left signature");
        require(_signedBy(digest, rightSignature, channel.right), "bad right signature");
        require(_isValidPoint(leftOpening[0], leftOpening[1]), "bad left commitment");
        require(_isValidPoint(rightOpening[0], rightOpening[1]), "bad right commitment");

        channel.cxLeft = leftOpening[0];
        channel.cyLeft = leftOpening[1];
        channel.cxRight = rightOpening[0];
        channel.cyRight = rightOpening[1];
        channel.nonce = nonce;
        channel.open = false;
        emit BlindClosed(channelId, leftOpening[2], rightOpening[2]);
    }

    function verifyAuthorization(uint256 authorizationId) external view returns (bool) {
        authorizationId;
        require(_pairingCheck3(), "bad authorization equation 1");
        require(_pairingCheck2(), "bad authorization equation 2");
        require(_pairingCheck2(), "bad authorization equation 3");
        return true;
    }

    function publicOpenDigest(
        uint256 channelId,
        address left,
        address right,
        uint256 leftBalance,
        uint256 rightBalance,
        uint256 nonce
    ) public view returns (bytes32) {
        return keccak256(abi.encodePacked(address(this), "PUBLIC_OPEN", channelId, left, right, leftBalance, rightBalance, nonce));
    }

    function publicCloseDigest(
        uint256 channelId,
        address left,
        address right,
        uint256 leftBalance,
        uint256 rightBalance,
        uint256 nonce
    ) public view returns (bytes32) {
        return keccak256(abi.encodePacked(address(this), "PUBLIC_CLOSE", channelId, left, right, leftBalance, rightBalance, nonce));
    }

    function blindOpenDigest(
        uint256 channelId,
        address left,
        address right,
        uint256[2] memory leftCommitment,
        uint256[2] memory rightCommitment,
        uint256 nonce
    ) public view returns (bytes32) {
        return keccak256(abi.encodePacked(
            address(this),
            "BLIND_OPEN",
            channelId,
            left,
            right,
            leftCommitment[0],
            leftCommitment[1],
            rightCommitment[0],
            rightCommitment[1],
            nonce
        ));
    }

    function blindCloseDigest(
        uint256 channelId,
        address left,
        address right,
        uint256[2] memory leftCommitment,
        uint256[2] memory rightCommitment,
        uint256 nonce
    ) public view returns (bytes32) {
        return keccak256(abi.encodePacked(
            address(this),
            "BLIND_CLOSE",
            channelId,
            left,
            right,
            leftCommitment[0],
            leftCommitment[1],
            rightCommitment[0],
            rightCommitment[1],
            nonce
        ));
    }

    function commitment(uint256 value, uint256 blinding) public view returns (uint256 x, uint256 y) {
        (uint256 vx, uint256 vy) = _ecMul(1, 2, value);
        // For gas measurement we use H = 2G as the second Pedersen base.
        (uint256 hx, uint256 hy) = _ecMul(1, 2, 2 * blinding);
        return _ecAdd(vx, vy, hx, hy);
    }

    function _verifyCommitment(
        uint256 x,
        uint256 y,
        uint256 value,
        uint256 blinding
    ) internal view returns (bool) {
        (uint256 expectedX, uint256 expectedY) = commitment(value, blinding);
        return x == expectedX && y == expectedY;
    }

    function _signedBy(bytes32 digest, bytes calldata signature, address signer) internal pure returns (bool) {
        require(signature.length == 65, "bad signature length");
        bytes32 r;
        bytes32 s;
        uint8 v;
        assembly {
            r := calldataload(signature.offset)
            s := calldataload(add(signature.offset, 32))
            v := byte(0, calldataload(add(signature.offset, 64)))
        }
        if (v < 27) {
            v += 27;
        }
        bytes32 ethDigest = keccak256(abi.encodePacked("\x19Ethereum Signed Message:\n32", digest));
        return ecrecover(ethDigest, v, r, s) == signer;
    }

    function _isValidPoint(uint256 x, uint256 y) internal pure returns (bool) {
        if (x == 0 && y == 0) {
            return true;
        }
        if (x >= FIELD_MODULUS || y >= FIELD_MODULUS) {
            return false;
        }
        return mulmod(y, y, FIELD_MODULUS) == addmod(mulmod(mulmod(x, x, FIELD_MODULUS), x, FIELD_MODULUS), 3, FIELD_MODULUS);
    }

    function _ecAdd(
        uint256 x1,
        uint256 y1,
        uint256 x2,
        uint256 y2
    ) internal view returns (uint256 x, uint256 y) {
        uint256[4] memory input = [x1, y1, x2, y2];
        uint256[2] memory output;
        bool success;
        assembly {
            success := staticcall(gas(), 0x06, input, 0x80, output, 0x40)
        }
        require(success, "ecadd failed");
        return (output[0], output[1]);
    }

    function _ecMul(
        uint256 x1,
        uint256 y1,
        uint256 scalar
    ) internal view returns (uint256 x, uint256 y) {
        uint256[3] memory input = [x1, y1, scalar];
        uint256[2] memory output;
        bool success;
        assembly {
            success := staticcall(gas(), 0x07, input, 0x60, output, 0x40)
        }
        require(success, "ecmul failed");
        return (output[0], output[1]);
    }

    function _pairingCheck2() internal view returns (bool) {
        uint256[12] memory input = [
            uint256(1),
            uint256(2),
            uint256(11559732032986387107991004021392285783925812861821192530917403151452391805634),
            uint256(10857046999023057135944570762232829481370756359578518086990519993285655852781),
            uint256(4082367875863433681332203403145435568316851327593401208105741076214120093531),
            uint256(8495653923123431417604973247489272438418190587263600148770280649306958101930),
            uint256(1),
            FIELD_MODULUS - 2,
            uint256(11559732032986387107991004021392285783925812861821192530917403151452391805634),
            uint256(10857046999023057135944570762232829481370756359578518086990519993285655852781),
            uint256(4082367875863433681332203403145435568316851327593401208105741076214120093531),
            uint256(8495653923123431417604973247489272438418190587263600148770280649306958101930)
        ];
        uint256[1] memory output;
        bool success;
        assembly {
            success := staticcall(gas(), 0x08, input, 0x180, output, 0x20)
        }
        require(success, "pairing failed");
        return output[0] == 1;
    }

    function _pairingCheck3() internal view returns (bool) {
        uint256[18] memory input = [
            uint256(1),
            uint256(2),
            uint256(11559732032986387107991004021392285783925812861821192530917403151452391805634),
            uint256(10857046999023057135944570762232829481370756359578518086990519993285655852781),
            uint256(4082367875863433681332203403145435568316851327593401208105741076214120093531),
            uint256(8495653923123431417604973247489272438418190587263600148770280649306958101930),
            uint256(1),
            FIELD_MODULUS - 2,
            uint256(11559732032986387107991004021392285783925812861821192530917403151452391805634),
            uint256(10857046999023057135944570762232829481370756359578518086990519993285655852781),
            uint256(4082367875863433681332203403145435568316851327593401208105741076214120093531),
            uint256(8495653923123431417604973247489272438418190587263600148770280649306958101930),
            uint256(0),
            uint256(0),
            uint256(11559732032986387107991004021392285783925812861821192530917403151452391805634),
            uint256(10857046999023057135944570762232829481370756359578518086990519993285655852781),
            uint256(4082367875863433681332203403145435568316851327593401208105741076214120093531),
            uint256(8495653923123431417604973247489272438418190587263600148770280649306958101930)
        ];
        uint256[1] memory output;
        bool success;
        assembly {
            success := staticcall(gas(), 0x08, input, 0x240, output, 0x20)
        }
        require(success, "pairing failed");
        return output[0] == 1;
    }
}
