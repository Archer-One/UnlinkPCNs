package shadowpay;

import org.aion.tetryon.G1;
import org.aion.tetryon.G1Point;

import java.math.BigInteger;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

public final class LockSigScheme {
    private LockSigScheme() {
    }

    public static KeyPair keyGen() throws Exception {
        BigInteger secretKey = Bn128.randomScalar();
        G1Point publicKey = Bn128.generatorMul(secretKey);
        G1ZkProofs.ScalarProof publicKeyProof = G1ZkProofs.proveScalar(
                org.aion.tetryon.Pairing.P1(),
                publicKey,
                secretKey,
                "locksig-public-key");
        return new KeyPair(secretKey, publicKey, publicKeyProof);
    }

    public static boolean verifyKey(KeyPair keyPair) throws Exception {
        return G1ZkProofs.verifyScalar(
                org.aion.tetryon.Pairing.P1(),
                keyPair.publicKey,
                keyPair.publicKeyProof,
                "locksig-public-key");
    }

    public static Signature sign(KeyPair keyPair, String message) throws Exception {
        BigInteger nonce = Bn128.randomScalar();
        G1Point nonceCommitment = Bn128.generatorMul(nonce);
        BigInteger challenge = challenge(keyPair.publicKey, nonceCommitment, message);
        BigInteger response = Bn128.addScalar(nonce, challenge.multiply(keyPair.secretKey));
        return new Signature(nonceCommitment, response);
    }

    public static boolean verify(G1Point publicKey, String message, Signature signature) throws Exception {
        BigInteger challenge = challenge(publicKey, signature.nonceCommitment, message);
        G1Point left = Bn128.generatorMul(signature.response);
        G1Point right = Bn128.add(signature.nonceCommitment, G1.mul(publicKey, challenge));
        return left.equals(right);
    }

    public static Lock lock(Signature leftSignature, Signature rightSignature) throws Exception {
        BigInteger lockedResponse = Bn128.addScalar(leftSignature.response, rightSignature.response);
        G1Point responseCommitment = Bn128.generatorMul(lockedResponse);
        G1Point expectedCommitment = Bn128.add(
                Bn128.generatorMul(leftSignature.response),
                Bn128.generatorMul(rightSignature.response));
        if (!responseCommitment.equals(expectedCommitment)) {
            throw new IllegalStateException("Lock response commitment failed consistency check");
        }
        return new Lock(lockedResponse, responseCommitment);
    }

    public static boolean verifyLock(Lock lock, Signature leftSignature, Signature rightSignature) throws Exception {
        G1Point expected = Bn128.add(
                Bn128.generatorMul(leftSignature.response),
                Bn128.generatorMul(rightSignature.response));
        return lock.responseCommitment.equals(expected);
    }

    public static Signature unlock(Lock lock, Signature rightSignature, G1Point leftNonceCommitment) {
        return new Signature(leftNonceCommitment, Bn128.subtractScalar(lock.lockedResponse, rightSignature.response));
    }

    public static Payment setup(List<KeyPair> channelKeys, List<String> channelMessages) throws Exception {
        if (channelKeys.size() != channelMessages.size()) {
            throw new IllegalArgumentException("Each channel needs one key and one message");
        }
        if (channelKeys.isEmpty()) {
            throw new IllegalArgumentException("A payment path needs at least one channel");
        }

        ArrayList<Signature> signatures = new ArrayList<>(channelKeys.size());
        for (int i = 0; i < channelKeys.size(); i++) {
            if (!verifyKey(channelKeys.get(i))) {
                throw new IllegalArgumentException("LockSig public-key proof failed at channel " + i);
            }
            signatures.add(sign(channelKeys.get(i), channelMessages.get(i)));
        }

        ArrayList<Lock> locks = new ArrayList<>(Math.max(0, signatures.size() - 1));
        for (int i = 0; i < signatures.size() - 1; i++) {
            locks.add(lock(signatures.get(i), signatures.get(i + 1)));
        }

        ArrayList<G1Point> publicKeys = new ArrayList<>(channelKeys.size());
        for (KeyPair key : channelKeys) {
            publicKeys.add(key.publicKey);
        }

        return new Payment(publicKeys, channelMessages, locks, signatures);
    }

    public static List<Signature> release(Payment payment, Signature receiverSignature) throws Exception {
        int n = payment.messages.size();
        if (!verify(payment.publicKeys.get(n - 1), payment.messages.get(n - 1), receiverSignature)) {
            throw new IllegalArgumentException("Receiver signature does not verify");
        }

        ArrayList<Signature> signatures = new ArrayList<>(Collections.nCopies(n, null));
        signatures.set(n - 1, receiverSignature);

        for (int i = payment.locks.size() - 1; i >= 0; i--) {
            Signature previous = unlock(
                    payment.locks.get(i),
                    signatures.get(i + 1),
                    payment.signatures.get(i).nonceCommitment);
            if (!verify(payment.publicKeys.get(i), payment.messages.get(i), previous)) {
                throw new IllegalStateException("Unlocked signature failed verification at channel " + i);
            }
            signatures.set(i, previous);
        }

        return Collections.unmodifiableList(signatures);
    }

    private static BigInteger challenge(G1Point publicKey, G1Point nonceCommitment, String message) throws Exception {
        return Bn128.hashToScalar(
                "locksig-schnorr-bn128",
                Bn128.pointBytes(publicKey),
                Bn128.pointBytes(nonceCommitment),
                Bn128.utf8(message));
    }

    public static final class KeyPair {
        private final BigInteger secretKey;
        private final G1Point publicKey;
        private final G1ZkProofs.ScalarProof publicKeyProof;

        private KeyPair(BigInteger secretKey, G1Point publicKey, G1ZkProofs.ScalarProof publicKeyProof) {
            this.secretKey = secretKey;
            this.publicKey = publicKey;
            this.publicKeyProof = publicKeyProof;
        }

        public BigInteger secretKey() {
            return secretKey;
        }

        public G1Point publicKey() {
            return publicKey;
        }

        public G1ZkProofs.ScalarProof publicKeyProof() {
            return publicKeyProof;
        }
    }

    public static final class Signature {
        private final G1Point nonceCommitment;
        private final BigInteger response;

        private Signature(G1Point nonceCommitment, BigInteger response) {
            this.nonceCommitment = nonceCommitment;
            this.response = Bn128.scalar(response);
        }

        public G1Point nonceCommitment() {
            return nonceCommitment;
        }

        public BigInteger response() {
            return response;
        }
    }

    public static final class Lock {
        private final BigInteger lockedResponse;
        private final G1Point responseCommitment;

        private Lock(BigInteger lockedResponse, G1Point responseCommitment) {
            this.lockedResponse = Bn128.scalar(lockedResponse);
            this.responseCommitment = responseCommitment;
        }

        public BigInteger lockedResponse() {
            return lockedResponse;
        }

        public G1Point responseCommitment() {
            return responseCommitment;
        }
    }

    public static final class Payment {
        private final List<G1Point> publicKeys;
        private final List<String> messages;
        private final List<Lock> locks;
        private final List<Signature> signatures;

        private Payment(List<G1Point> publicKeys, List<String> messages, List<Lock> locks, List<Signature> signatures) {
            this.publicKeys = Collections.unmodifiableList(new ArrayList<>(publicKeys));
            this.messages = Collections.unmodifiableList(new ArrayList<>(messages));
            this.locks = Collections.unmodifiableList(new ArrayList<>(locks));
            this.signatures = Collections.unmodifiableList(new ArrayList<>(signatures));
        }

        public List<G1Point> publicKeys() {
            return publicKeys;
        }

        public List<String> messages() {
            return messages;
        }

        public List<Lock> locks() {
            return locks;
        }

        public List<Signature> signatures() {
            return signatures;
        }
    }
}
