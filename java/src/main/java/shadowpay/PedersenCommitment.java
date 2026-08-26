package shadowpay;

import org.aion.tetryon.G1Point;
import org.aion.tetryon.Pairing;

import java.math.BigInteger;

public final class PedersenCommitment {
    private static final String DOMAIN = "shadowpay-pedersen";

    private PedersenCommitment() {
    }

    public static G1Point valueBase() {
        return Pairing.P1();
    }

    public static G1Point blindingBase() throws Exception {
        BigInteger scalar = Bn128.hashToScalar(DOMAIN, Bn128.utf8("h1"));
        return Bn128.generatorMul(scalar);
    }

    public static Commitment commit(BigInteger value) throws Exception {
        return commit(value, Bn128.randomScalar());
    }

    public static Commitment commit(BigInteger value, BigInteger blinding) throws Exception {
        G1Point valuePart = Bn128.mul(valueBase(), value);
        G1Point blindingPart = Bn128.mul(blindingBase(), blinding);
        return new Commitment(Bn128.add(valuePart, blindingPart), Bn128.scalar(value), Bn128.scalar(blinding));
    }

    public static boolean verifyOpening(G1Point commitment, BigInteger value, BigInteger blinding) throws Exception {
        return commit(value, blinding).point.equals(commitment);
    }

    public static OpeningProof proveOpening(G1Point commitment, BigInteger value, BigInteger blinding, String context)
            throws Exception {
        BigInteger nonceValue = Bn128.randomScalar();
        BigInteger nonceBlinding = Bn128.randomScalar();
        G1Point nonceCommitment = Bn128.add(
                Bn128.mul(valueBase(), nonceValue),
                Bn128.mul(blindingBase(), nonceBlinding));
        BigInteger challenge = proofChallenge("pedersen-open", context, commitment, nonceCommitment);
        BigInteger responseValue = Bn128.addScalar(nonceValue, challenge.multiply(value));
        BigInteger responseBlinding = Bn128.addScalar(nonceBlinding, challenge.multiply(blinding));
        return new OpeningProof(nonceCommitment, responseValue, responseBlinding);
    }

    public static boolean verifyOpeningProof(G1Point commitment, OpeningProof proof, String context) throws Exception {
        BigInteger challenge = proofChallenge("pedersen-open", context, commitment, proof.nonceCommitment);
        G1Point left = Bn128.add(
                Bn128.mul(valueBase(), proof.responseValue),
                Bn128.mul(blindingBase(), proof.responseBlinding));
        G1Point right = Bn128.add(proof.nonceCommitment, Bn128.mul(commitment, challenge));
        return left.equals(right);
    }

    private static BigInteger proofChallenge(String domain, String context, G1Point commitment, G1Point nonceCommitment)
            throws Exception {
        return Bn128.hashToScalar(
                domain,
                Bn128.utf8(context),
                Bn128.pointBytes(commitment),
                Bn128.pointBytes(nonceCommitment));
    }

    public static final class Commitment {
        private final G1Point point;
        private final BigInteger value;
        private final BigInteger blinding;

        private Commitment(G1Point point, BigInteger value, BigInteger blinding) {
            this.point = point;
            this.value = value;
            this.blinding = blinding;
        }

        public G1Point point() {
            return point;
        }

        public BigInteger value() {
            return value;
        }

        public BigInteger blinding() {
            return blinding;
        }
    }

    public static final class OpeningProof {
        private final G1Point nonceCommitment;
        private final BigInteger responseValue;
        private final BigInteger responseBlinding;

        private OpeningProof(G1Point nonceCommitment, BigInteger responseValue, BigInteger responseBlinding) {
            this.nonceCommitment = nonceCommitment;
            this.responseValue = Bn128.scalar(responseValue);
            this.responseBlinding = Bn128.scalar(responseBlinding);
        }

        public G1Point nonceCommitment() {
            return nonceCommitment;
        }

        public BigInteger responseValue() {
            return responseValue;
        }

        public BigInteger responseBlinding() {
            return responseBlinding;
        }
    }
}
