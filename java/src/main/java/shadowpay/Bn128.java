package shadowpay;

import org.aion.tetryon.Fp2;
import org.aion.tetryon.G1;
import org.aion.tetryon.G1Point;
import org.aion.tetryon.G2;
import org.aion.tetryon.G2Point;
import org.aion.tetryon.Pairing;
import org.aion.tetryon.Util;

import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;

final class Bn128 {
    static final BigInteger ORDER = new BigInteger(
            "21888242871839275222246405745257275088548364400416034343698204186575808495617");

    private static final SecureRandom RANDOM = new SecureRandom();

    private Bn128() {
    }

    static BigInteger randomScalar() {
        BigInteger scalar;
        do {
            scalar = new BigInteger(ORDER.bitLength(), RANDOM).mod(ORDER);
        } while (scalar.signum() == 0);
        return scalar;
    }

    static BigInteger scalar(BigInteger value) {
        BigInteger scalar = value.mod(ORDER);
        if (scalar.signum() < 0) {
            return scalar.add(ORDER);
        }
        return scalar;
    }

    static BigInteger addScalar(BigInteger left, BigInteger right) {
        return scalar(left.add(right));
    }

    static BigInteger subtractScalar(BigInteger left, BigInteger right) {
        return scalar(left.subtract(right));
    }

    static G1Point generatorMul(BigInteger scalar) throws Exception {
        return mul(Pairing.P1(), scalar);
    }

    static G1Point mul(G1Point point, BigInteger scalar) throws Exception {
        BigInteger normalized = scalar(scalar);
        if (normalized.signum() == 0 || point.isZero()) {
            return G1Point.INF;
        }
        return G1.mul(point, normalized);
    }

    static G2Point generator2Mul(BigInteger scalar) {
        return G2.ECTwistMul(Pairing.P2(), scalar(scalar));
    }

    static G1Point add(G1Point left, G1Point right) throws Exception {
        if (left.isZero()) {
            return right;
        }
        if (right.isZero()) {
            return left;
        }
        return G1.add(left, right);
    }

    static G1Point subtract(G1Point left, G1Point right) throws Exception {
        if (right.isZero()) {
            return left;
        }
        return G1.add(left, G1.negate(right));
    }

    static G1Point hashToG1(String domain, String message) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        byte[] bytes = digest.digest((domain + ":" + message).getBytes(StandardCharsets.UTF_8));
        return G1.HashToG1_1(new BigInteger(1, bytes).mod(ORDER));
    }

    static BigInteger hashToScalar(String domain, byte[]... inputs) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        digest.update(domain.getBytes(StandardCharsets.UTF_8));
        for (byte[] input : inputs) {
            digest.update((byte) (input.length >>> 24));
            digest.update((byte) (input.length >>> 16));
            digest.update((byte) (input.length >>> 8));
            digest.update((byte) input.length);
            digest.update(input);
        }
        return scalar(new BigInteger(1, digest.digest()));
    }

    static byte[] utf8(String value) {
        return value.getBytes(StandardCharsets.UTF_8);
    }

    static byte[] pointBytes(G1Point point) {
        return Util.serializeG1(point);
    }

    static G2Point negate(G2Point point) {
        if (point.isZero()) {
            return new G2Point(Fp2.zero(), Fp2.zero());
        }
        BigInteger modulus = Fp2.FIELD_MODULUS;
        return new G2Point(point.x, new Fp2(
                point.y.a.signum() == 0 ? BigInteger.ZERO : modulus.subtract(point.y.a).mod(modulus),
                point.y.b.signum() == 0 ? BigInteger.ZERO : modulus.subtract(point.y.b).mod(modulus)));
    }
}
