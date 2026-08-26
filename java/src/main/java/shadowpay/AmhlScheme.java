package shadowpay;

import org.aion.tetryon.G1Point;

import java.math.BigInteger;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

public final class AmhlScheme {
    private AmhlScheme() {
    }

    public static Setup setup(int channelCount) throws Exception {
        if (channelCount < 1) {
            throw new IllegalArgumentException("A payment path needs at least one channel");
        }

        BigInteger[] openings = new BigInteger[channelCount];
        BigInteger[] offsets = new BigInteger[Math.max(0, channelCount - 1)];
        G1Point[] locks = new G1Point[channelCount];
        G1Point[] offsetCommitments = new G1Point[offsets.length];
        G1ZkProofs.ScalarProof[] offsetProofs = new G1ZkProofs.ScalarProof[offsets.length];

        openings[channelCount - 1] = Bn128.randomScalar();
        for (int i = channelCount - 2; i >= 0; i--) {
            offsets[i] = Bn128.randomScalar();
            openings[i] = Bn128.addScalar(openings[i + 1], offsets[i]);
        }

        for (int i = 0; i < channelCount; i++) {
            locks[i] = Bn128.generatorMul(openings[i]);
        }
        for (int i = 0; i < offsets.length; i++) {
            offsetCommitments[i] = Bn128.generatorMul(offsets[i]);
            offsetProofs[i] = G1ZkProofs.proveScalar(
                    org.aion.tetryon.Pairing.P1(),
                    offsetCommitments[i],
                    offsets[i],
                    offsetProofContext(i));
        }

        return new Setup(openings, offsets, locks, offsetCommitments, offsetProofs);
    }

    public static List<BigInteger> release(Setup setup, BigInteger receiverOpening) throws Exception {
        if (!verifyOpening(setup.locks.get(setup.locks.size() - 1), receiverOpening)) {
            throw new IllegalArgumentException("Receiver opening does not satisfy the final AMHL lock");
        }

        ArrayList<BigInteger> openings = new ArrayList<>(Collections.nCopies(setup.locks.size(), BigInteger.ZERO));
        openings.set(setup.locks.size() - 1, Bn128.scalar(receiverOpening));

        for (int i = setup.offsets.size() - 1; i >= 0; i--) {
            BigInteger previous = Bn128.addScalar(openings.get(i + 1), setup.offsets.get(i));
            if (!verifyOpening(setup.locks.get(i), previous)) {
                throw new IllegalStateException("Derived AMHL opening failed verification at channel " + i);
            }
            openings.set(i, previous);
        }

        return Collections.unmodifiableList(openings);
    }

    public static boolean verifySetup(Setup setup) throws Exception {
        if (setup.locks.size() != setup.offsets.size() + 1
                || setup.offsets.size() != setup.offsetCommitments.size()
                || setup.offsets.size() != setup.offsetProofs.size()) {
            return false;
        }
        for (int i = 0; i < setup.offsets.size(); i++) {
            if (!Bn128.generatorMul(setup.offsets.get(i)).equals(setup.offsetCommitments.get(i))) {
                return false;
            }
            G1Point expectedLeftLock = Bn128.add(setup.locks.get(i + 1), setup.offsetCommitments.get(i));
            if (!expectedLeftLock.equals(setup.locks.get(i))) {
                return false;
            }
            if (!G1ZkProofs.verifyScalar(
                    org.aion.tetryon.Pairing.P1(),
                    setup.offsetCommitments.get(i),
                    setup.offsetProofs.get(i),
                    offsetProofContext(i))) {
                return false;
            }
        }
        return true;
    }

    public static boolean verifyOpening(G1Point lock, BigInteger opening) throws Exception {
        return Bn128.generatorMul(opening).equals(lock);
    }

    private static String offsetProofContext(int index) {
        return "amhl-offset-" + index;
    }

    public static final class Setup {
        private final List<BigInteger> openings;
        private final List<BigInteger> offsets;
        private final List<G1Point> locks;
        private final List<G1Point> offsetCommitments;
        private final List<G1ZkProofs.ScalarProof> offsetProofs;

        private Setup(
                BigInteger[] openings,
                BigInteger[] offsets,
                G1Point[] locks,
                G1Point[] offsetCommitments,
                G1ZkProofs.ScalarProof[] offsetProofs) {
            this.openings = immutable(openings);
            this.offsets = immutable(offsets);
            this.locks = immutable(locks);
            this.offsetCommitments = immutable(offsetCommitments);
            this.offsetProofs = immutable(offsetProofs);
        }

        public List<BigInteger> openings() {
            return openings;
        }

        public List<BigInteger> offsets() {
            return offsets;
        }

        public List<G1Point> locks() {
            return locks;
        }

        public List<G1Point> offsetCommitments() {
            return offsetCommitments;
        }

        public List<G1ZkProofs.ScalarProof> offsetProofs() {
            return offsetProofs;
        }

        private static <T> List<T> immutable(T[] items) {
            ArrayList<T> list = new ArrayList<>(items.length);
            Collections.addAll(list, items);
            return Collections.unmodifiableList(list);
        }
    }
}
