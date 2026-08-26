package shadowpay;

import org.aion.tetryon.G1Point;

import java.math.BigInteger;

public final class G1ZkProofs {
    private G1ZkProofs() {
    }

    public static ScalarProof proveScalar(G1Point base, G1Point publicPoint, BigInteger witness, String context)
            throws Exception {
        BigInteger nonce = Bn128.randomScalar();
        G1Point commitment = Bn128.mul(base, nonce);
        BigInteger challenge = scalarChallenge("zk-scalar", context, base, publicPoint, commitment);
        BigInteger response = Bn128.addScalar(nonce, challenge.multiply(witness));
        return new ScalarProof(commitment, response);
    }

    public static boolean verifyScalar(G1Point base, G1Point publicPoint, ScalarProof proof, String context)
            throws Exception {
        BigInteger challenge = scalarChallenge("zk-scalar", context, base, publicPoint, proof.commitment);
        G1Point left = Bn128.mul(base, proof.response);
        G1Point right = Bn128.add(proof.commitment, Bn128.mul(publicPoint, challenge));
        return left.equals(right);
    }

    public static DleqProof proveDleq(
            G1Point baseA,
            G1Point pointA,
            G1Point baseB,
            G1Point pointB,
            BigInteger witness,
            String context) throws Exception {
        BigInteger nonce = Bn128.randomScalar();
        G1Point commitmentA = Bn128.mul(baseA, nonce);
        G1Point commitmentB = Bn128.mul(baseB, nonce);
        BigInteger challenge = dleqChallenge(context, baseA, pointA, baseB, pointB, commitmentA, commitmentB);
        BigInteger response = Bn128.addScalar(nonce, challenge.multiply(witness));
        return new DleqProof(commitmentA, commitmentB, response);
    }

    public static boolean verifyDleq(
            G1Point baseA,
            G1Point pointA,
            G1Point baseB,
            G1Point pointB,
            DleqProof proof,
            String context) throws Exception {
        BigInteger challenge = dleqChallenge(context, baseA, pointA, baseB, pointB, proof.commitmentA, proof.commitmentB);
        G1Point leftA = Bn128.mul(baseA, proof.response);
        G1Point rightA = Bn128.add(proof.commitmentA, Bn128.mul(pointA, challenge));
        G1Point leftB = Bn128.mul(baseB, proof.response);
        G1Point rightB = Bn128.add(proof.commitmentB, Bn128.mul(pointB, challenge));
        return leftA.equals(rightA) && leftB.equals(rightB);
    }

    private static BigInteger scalarChallenge(String domain, String context, G1Point base, G1Point publicPoint, G1Point commitment)
            throws Exception {
        return Bn128.hashToScalar(
                domain,
                Bn128.utf8(context),
                Bn128.pointBytes(base),
                Bn128.pointBytes(publicPoint),
                Bn128.pointBytes(commitment));
    }

    private static BigInteger dleqChallenge(
            String context,
            G1Point baseA,
            G1Point pointA,
            G1Point baseB,
            G1Point pointB,
            G1Point commitmentA,
            G1Point commitmentB) throws Exception {
        return Bn128.hashToScalar(
                "zk-dleq",
                Bn128.utf8(context),
                Bn128.pointBytes(baseA),
                Bn128.pointBytes(pointA),
                Bn128.pointBytes(baseB),
                Bn128.pointBytes(pointB),
                Bn128.pointBytes(commitmentA),
                Bn128.pointBytes(commitmentB));
    }

    public static final class ScalarProof {
        private final G1Point commitment;
        private final BigInteger response;

        private ScalarProof(G1Point commitment, BigInteger response) {
            this.commitment = commitment;
            this.response = Bn128.scalar(response);
        }

        public G1Point commitment() {
            return commitment;
        }

        public BigInteger response() {
            return response;
        }
    }

    public static final class DleqProof {
        private final G1Point commitmentA;
        private final G1Point commitmentB;
        private final BigInteger response;

        private DleqProof(G1Point commitmentA, G1Point commitmentB, BigInteger response) {
            this.commitmentA = commitmentA;
            this.commitmentB = commitmentB;
            this.response = Bn128.scalar(response);
        }

        public G1Point commitmentA() {
            return commitmentA;
        }

        public G1Point commitmentB() {
            return commitmentB;
        }

        public BigInteger response() {
            return response;
        }
    }
}
