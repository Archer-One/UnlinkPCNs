package shadowpay;

import org.aion.tetryon.G1;
import org.aion.tetryon.G1Point;
import org.aion.tetryon.G2Point;
import org.aion.tetryon.Pairing;

import java.math.BigInteger;

public final class VrsucScheme {
    private static final String DOMAIN = "unlinkpcn-vrsuc";

    private VrsucScheme() {
    }

    public static Bases setupBases() throws Exception {
        return new Bases(
                Pairing.P1(),
                Bn128.hashToG1(DOMAIN, "D"),
                Bn128.hashToG1(DOMAIN, "V"),
                Bn128.hashToG1(DOMAIN, "R"),
                Pairing.P2());
    }

    public static BigInteger domain(String channelId) throws Exception {
        return Bn128.hashToScalar(DOMAIN + "-channel-domain", Bn128.utf8(channelId));
    }

    public static KeyPair keyGen() {
        BigInteger secretKey = Bn128.randomScalar();
        return new KeyPair(secretKey, Bn128.generator2Mul(secretKey));
    }

    public static Commitment com(State state, BigInteger version) throws Exception {
        return com(state, version, Bn128.randomScalar());
    }

    public static Commitment com(State state, BigInteger version, BigInteger randomness) throws Exception {
        Bases bases = setupBases();
        G1Point point = Bn128.add(
                Bn128.add(Bn128.mul(bases.valueBase, state.value), Bn128.mul(bases.domainBase, state.domain)),
                Bn128.add(Bn128.mul(bases.versionBase, version), Bn128.mul(bases.randomnessBase, randomness)));
        return new Commitment(point, state, Bn128.scalar(version), Bn128.scalar(randomness));
    }

    public static boolean vfCom(Commitment commitment) throws Exception {
        return com(commitment.state, commitment.version, commitment.randomness).point.equals(commitment.point);
    }

    public static Signature authCom(G1Point commitment, BigInteger secretKey) throws Exception {
        Bases bases = setupBases();
        BigInteger y = Bn128.scalar(secretKey);
        BigInteger s = Bn128.randomScalar();
        BigInteger invS = s.modInverse(Bn128.ORDER);
        G1Point zNumerator = Bn128.add(bases.valueBase, Bn128.mul(commitment, y));
        G1Point z = Bn128.mul(zNumerator, invS);
        G1Point sG1 = Bn128.mul(bases.valueBase, s);
        G2Point sG2 = Bn128.generator2Mul(s);
        G1Point t = Bn128.mul(bases.randomnessBase, y.multiply(invS));
        return new Signature(z, sG1, sG2, t);
    }

    public static AuthenticatedCommitment authCom(Commitment commitment, BigInteger secretKey) throws Exception {
        if (!vfCom(commitment)) {
            throw new IllegalArgumentException("V-RSUC commitment opening is invalid");
        }
        return new AuthenticatedCommitment(commitment, authCom(commitment.point, secretKey));
    }

    public static boolean vfAuth(G1Point commitment, Signature signature, G2Point verificationKey) throws Exception {
        boolean[] equations = authEquationResults(commitment, signature, verificationKey);
        return equations[0] && equations[1] && equations[2];
    }

    public static boolean[] authEquationResults(G1Point commitment, Signature signature, G2Point verificationKey)
            throws Exception {
        Bases bases = setupBases();
        if (signature.s.isZero()) {
            return new boolean[]{false, false, false};
        }
        return new boolean[]{
                pairingEqualsProduct(signature.z, signature.sHat, bases.valueBase, bases.baseHat, commitment, verificationKey),
                pairingEquals(signature.s, bases.baseHat, bases.valueBase, signature.sHat),
                pairingEquals(signature.t, signature.sHat, bases.randomnessBase, verificationKey)
        };
    }

    public static boolean vfAuth(AuthenticatedCommitment authenticated, G2Point verificationKey) throws Exception {
        return vfCom(authenticated.commitment) && vfAuth(authenticated.commitment.point, authenticated.signature, verificationKey);
    }

    public static Rerandomized rdmAC(AuthenticatedCommitment authenticated) throws Exception {
        Bases bases = setupBases();
        BigInteger delta = Bn128.randomScalar();
        BigInteger sPrime = Bn128.randomScalar();
        BigInteger invSPrime = sPrime.modInverse(Bn128.ORDER);
        Commitment old = authenticated.commitment;
        Signature sig = authenticated.signature;
        G1Point newPoint = Bn128.add(old.point, Bn128.mul(bases.randomnessBase, delta));
        Commitment newCommitment = new Commitment(
                newPoint,
                old.state,
                old.version,
                Bn128.addScalar(old.randomness, delta));
        G1Point z = Bn128.mul(Bn128.add(sig.z, Bn128.mul(sig.t, delta)), invSPrime);
        Signature newSignature = new Signature(
                z,
                Bn128.mul(sig.s, sPrime),
                org.aion.tetryon.G2.ECTwistMul(sig.sHat, Bn128.scalar(sPrime)),
                Bn128.mul(sig.t, invSPrime));
        return new Rerandomized(delta, new AuthenticatedCommitment(newCommitment, newSignature));
    }

    public static AuthenticatedCommitment updAC(
            AuthenticatedCommitment authenticated,
            BigInteger deltaValue,
            BigInteger secretKey) throws Exception {
        return update(authenticated, deltaValue, BigInteger.ZERO, secretKey);
    }

    public static AuthenticatedCommitment vUpdAC(
            AuthenticatedCommitment authenticated,
            BigInteger deltaValue,
            BigInteger secretKey) throws Exception {
        return update(authenticated, deltaValue, BigInteger.ONE, secretKey);
    }

    public static boolean vfUpd(
            AuthenticatedCommitment input,
            BigInteger deltaValue,
            AuthenticatedCommitment successor,
            G2Point verificationKey) throws Exception {
        return verifyUpdate(input, deltaValue, BigInteger.ZERO, successor, verificationKey);
    }

    public static boolean vVfUpd(
            AuthenticatedCommitment input,
            BigInteger deltaValue,
            AuthenticatedCommitment successor,
            G2Point verificationKey) throws Exception {
        return verifyUpdate(input, deltaValue, BigInteger.ONE, successor, verificationKey);
    }

    private static AuthenticatedCommitment update(
            AuthenticatedCommitment authenticated,
            BigInteger deltaValue,
            BigInteger deltaVersion,
            BigInteger secretKey) throws Exception {
        KeyPair derived = new KeyPair(Bn128.scalar(secretKey), Bn128.generator2Mul(secretKey));
        if (!vfAuth(authenticated, derived.verificationKey)) {
            throw new IllegalArgumentException("Input V-RSUC authentication is invalid");
        }
        Bases bases = setupBases();
        Commitment old = authenticated.commitment;
        G1Point newPoint = Bn128.add(
                Bn128.add(old.point, Bn128.mul(bases.valueBase, deltaValue)),
                Bn128.mul(bases.versionBase, deltaVersion));
        State newState = new State(Bn128.addScalar(old.state.value, deltaValue), old.state.domain);
        Commitment newCommitment = new Commitment(
                newPoint,
                newState,
                Bn128.addScalar(old.version, deltaVersion),
                old.randomness);
        return authCom(newCommitment, secretKey);
    }

    private static boolean verifyUpdate(
            AuthenticatedCommitment input,
            BigInteger deltaValue,
            BigInteger deltaVersion,
            AuthenticatedCommitment successor,
            G2Point verificationKey) throws Exception {
        Bases bases = setupBases();
        G1Point expected = Bn128.add(
                Bn128.add(input.commitment.point, Bn128.mul(bases.valueBase, deltaValue)),
                Bn128.mul(bases.versionBase, deltaVersion));
        return vfAuth(input, verificationKey)
                && expected.equals(successor.commitment.point)
                && vfAuth(successor, verificationKey);
    }

    private static boolean pairingEquals(G1Point leftG1, G2Point leftG2, G1Point rightG1, G2Point rightG2)
            throws Exception {
        return Pairing.pairing(
                new G1Point[]{leftG1, rightG1},
                new G2Point[]{leftG2, Bn128.negate(rightG2)});
    }

    private static boolean pairingEqualsProduct(
            G1Point leftG1,
            G2Point leftG2,
            G1Point rightA1,
            G2Point rightA2,
            G1Point rightB1,
            G2Point rightB2) throws Exception {
        return Pairing.pairing(
                new G1Point[]{leftG1, rightA1, rightB1},
                new G2Point[]{leftG2, Bn128.negate(rightA2), Bn128.negate(rightB2)});
    }

    public static final class Bases {
        private final G1Point valueBase;
        private final G1Point domainBase;
        private final G1Point versionBase;
        private final G1Point randomnessBase;
        private final G2Point baseHat;

        private Bases(G1Point valueBase, G1Point domainBase, G1Point versionBase, G1Point randomnessBase, G2Point baseHat) {
            this.valueBase = valueBase;
            this.domainBase = domainBase;
            this.versionBase = versionBase;
            this.randomnessBase = randomnessBase;
            this.baseHat = baseHat;
        }
    }

    public static final class KeyPair {
        private final BigInteger secretKey;
        private final G2Point verificationKey;

        private KeyPair(BigInteger secretKey, G2Point verificationKey) {
            this.secretKey = Bn128.scalar(secretKey);
            this.verificationKey = verificationKey;
        }

        public BigInteger secretKey() {
            return secretKey;
        }

        public G2Point verificationKey() {
            return verificationKey;
        }
    }

    public static final class State {
        private final BigInteger value;
        private final BigInteger domain;

        public State(BigInteger value, BigInteger domain) {
            this.value = Bn128.scalar(value);
            this.domain = Bn128.scalar(domain);
        }

        public BigInteger value() {
            return value;
        }

        public BigInteger domain() {
            return domain;
        }
    }

    public static final class Commitment {
        private final G1Point point;
        private final State state;
        private final BigInteger version;
        private final BigInteger randomness;

        private Commitment(G1Point point, State state, BigInteger version, BigInteger randomness) {
            this.point = point;
            this.state = state;
            this.version = Bn128.scalar(version);
            this.randomness = Bn128.scalar(randomness);
        }

        public G1Point point() {
            return point;
        }

        public State state() {
            return state;
        }

        public BigInteger version() {
            return version;
        }

        public BigInteger randomness() {
            return randomness;
        }
    }

    public static final class Signature {
        private final G1Point z;
        private final G1Point s;
        private final G2Point sHat;
        private final G1Point t;

        private Signature(G1Point z, G1Point s, G2Point sHat, G1Point t) {
            this.z = z;
            this.s = s;
            this.sHat = sHat;
            this.t = t;
        }

        public G1Point z() {
            return z;
        }

        public G1Point s() {
            return s;
        }

        public G2Point sHat() {
            return sHat;
        }

        public G1Point t() {
            return t;
        }
    }

    public static final class AuthenticatedCommitment {
        private final Commitment commitment;
        private final Signature signature;

        private AuthenticatedCommitment(Commitment commitment, Signature signature) {
            this.commitment = commitment;
            this.signature = signature;
        }

        public Commitment commitment() {
            return commitment;
        }

        public Signature signature() {
            return signature;
        }
    }

    public static final class Rerandomized {
        private final BigInteger randomnessDelta;
        private final AuthenticatedCommitment authenticatedCommitment;

        private Rerandomized(BigInteger randomnessDelta, AuthenticatedCommitment authenticatedCommitment) {
            this.randomnessDelta = Bn128.scalar(randomnessDelta);
            this.authenticatedCommitment = authenticatedCommitment;
        }

        public BigInteger randomnessDelta() {
            return randomnessDelta;
        }

        public AuthenticatedCommitment authenticatedCommitment() {
            return authenticatedCommitment;
        }
    }
}
