package shadowpay;

import org.aion.tetryon.G1;
import org.aion.tetryon.G1Point;
import org.aion.tetryon.G2Point;
import org.aion.tetryon.GtPoint;
import org.aion.tetryon.Pairing;

import java.math.BigInteger;

public final class PairingSmoke {
    private PairingSmoke() {
    }

    public static void main(String[] args) throws Exception {
        G1Point p = Pairing.P1();
        G2Point q = Pairing.P2();
        BigInteger s = BigInteger.valueOf(7);
        G1Point sp = G1.mul(p, s);
        G2Point sq = Bn128.generator2Mul(s);
        GtPoint left = Pairing.myPairing(sp, q);
        GtPoint right = Pairing.myPairing(p, sq);

        System.out.println("myPair bilinear equality = " + left.equals(right));
        System.out.println("ecPair p,-p = " + Pairing.pairing(
                new G1Point[]{p, G1.negate(p)},
                new G2Point[]{q, q}));
        System.out.println("ecPair sp,p with q,-sq = " + Pairing.pairing(
                new G1Point[]{sp, p},
                new G2Point[]{q, Bn128.negate(sq)}));
    }
}
