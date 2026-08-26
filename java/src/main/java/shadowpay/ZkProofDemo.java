package shadowpay;

import org.aion.tetryon.G1Point;
import org.aion.tetryon.Pairing;

import java.math.BigInteger;

public final class ZkProofDemo {
    private ZkProofDemo() {
    }

    public static void main(String[] args) throws Exception {
        BigInteger witness = Bn128.randomScalar();
        G1Point baseA = Pairing.P1();
        G1Point pointA = Bn128.mul(baseA, witness);
        G1Point baseB = PedersenCommitment.blindingBase();
        G1Point pointB = Bn128.mul(baseB, witness);

        G1ZkProofs.ScalarProof scalarProof = G1ZkProofs.proveScalar(baseA, pointA, witness, "zk-demo-scalar");
        G1ZkProofs.DleqProof dleqProof = G1ZkProofs.proveDleq(
                baseA,
                pointA,
                baseB,
                pointB,
                witness,
                "zk-demo-dleq");

        PedersenCommitment.Commitment commitment = PedersenCommitment.commit(BigInteger.valueOf(12345));
        PedersenCommitment.OpeningProof openingProof = PedersenCommitment.proveOpening(
                commitment.point(),
                commitment.value(),
                commitment.blinding(),
                "zk-demo-open");

        boolean scalarOk = G1ZkProofs.verifyScalar(baseA, pointA, scalarProof, "zk-demo-scalar");
        boolean dleqOk = G1ZkProofs.verifyDleq(baseA, pointA, baseB, pointB, dleqProof, "zk-demo-dleq");
        boolean openingOk = PedersenCommitment.verifyOpeningProof(commitment.point(), openingProof, "zk-demo-open");

        if (!scalarOk || !dleqOk || !openingOk) {
            throw new IllegalStateException("ZKP verification failed");
        }

        System.out.println("ZKP demo ok");
        System.out.println("scalar proof = " + scalarOk);
        System.out.println("dleq proof = " + dleqOk);
        System.out.println("pedersen opening proof = " + openingOk);
    }
}
