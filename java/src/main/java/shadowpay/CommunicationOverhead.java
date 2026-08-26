package shadowpay;

public final class CommunicationOverhead {
    private static final int NODE_COUNT = 10;
    private static final int CHANNEL_COUNT = NODE_COUNT - 1;
    private static final int[] PAYMENT_COUNTS = {30, 60, 90, 120, 150, 180, 210, 240, 270, 300};

    private static final int SCALAR_BYTES = 32;
    private static final int G1_BYTES = 64;
    private static final int G2_BYTES = 128;

    private static final int SCALAR_PROOF_BYTES = G1_BYTES + SCALAR_BYTES;
    private static final int SCHNORR_SIGNATURE_BYTES = G1_BYTES + SCALAR_BYTES;
    private static final int LOCKSIG_LOCK_BYTES = G1_BYTES + SCALAR_BYTES;
    private static final int PEDERSEN_OPENING_PROOF_BYTES = G1_BYTES + 2 * SCALAR_BYTES;
    private static final int VRSUC_SIGNATURE_BYTES = 3 * G1_BYTES + G2_BYTES;
    private static final int VRSUC_AUTHENTICATED_COMMITMENT_BYTES = G1_BYTES + VRSUC_SIGNATURE_BYTES;

    private CommunicationOverhead() {
    }

    public static void main(String[] args) {
        printAssumptions();
        long amhl = amhlBytes(CHANNEL_COUNT);
        long lockSig = lockSigBytes(CHANNEL_COUNT);
        long blitz = blitzBytes(CHANNEL_COUNT);
        long shadowPay = shadowPayBytes(CHANNEL_COUNT - 2);

        printScheme("AMHL", amhl);
        printScheme("LockSig", lockSig);
        printScheme("Blitz", blitz);
        printScheme("UnlinkPCN", shadowPay);
        printEvaluation(amhl, lockSig, blitz, shadowPay);
    }

    private static void printAssumptions() {
        System.out.println("Communication overhead for a 10-node payment path");
        System.out.println("Each value is total bytes for {30, 60, 90, 120, 150, 180, 210, 240, 270, 300} payments.");
        System.out.println("Encoding: BN128 G1 point = 64 bytes, scalar/field element = 32 bytes.");
        System.out.println("Accounting includes public cryptographic artifacts: locks, commitments, proofs, signatures, and openings.");
        System.out.println();
    }

    private static void printScheme(String name, long perPaymentBytes) {
        System.out.printf("%s per payment: %d bytes%n", name, perPaymentBytes);
        System.out.print(name + " totals: {");
        for (int i = 0; i < PAYMENT_COUNTS.length; i++) {
            if (i > 0) {
                System.out.print(", ");
            }
            System.out.print(perPaymentBytes * PAYMENT_COUNTS[i]);
        }
        System.out.println("}");
        System.out.println();
    }

    private static void printEvaluation(long amhl, long lockSig, long blitz, long shadowPay) {
        System.out.println("Evaluation summary");
        System.out.printf("UnlinkPCN is %.2f%% smaller than Blitz.%n", reduction(shadowPay, blitz));
        System.out.printf("UnlinkPCN is %.2f%% smaller than LockSig.%n", reduction(shadowPay, lockSig));
        System.out.printf("UnlinkPCN is %.2f%% larger than AMHL.%n", increase(shadowPay, amhl));
        System.out.println("Because each scheme has fixed communication per payment, total overhead grows linearly with the number of payments.");
    }

    private static double reduction(long candidate, long baseline) {
        return 100.0 * (baseline - candidate) / baseline;
    }

    private static double increase(long candidate, long baseline) {
        return 100.0 * (candidate - baseline) / baseline;
    }

    private static long amhlBytes(int channelCount) {
        long locks = (long) channelCount * G1_BYTES;
        long offsetCommitments = (long) (channelCount - 1) * G1_BYTES;
        long offsetProofs = (long) (channelCount - 1) * SCALAR_PROOF_BYTES;
        long releasedOpenings = (long) channelCount * SCALAR_BYTES;
        return locks + offsetCommitments + offsetProofs + releasedOpenings;
    }

    private static long lockSigBytes(int channelCount) {
        if (channelCount <= 0) {
            return 0;
        }
        long publicKeys = (long) channelCount * G1_BYTES;
        long publicKeyProofs = (long) channelCount * SCALAR_PROOF_BYTES;
        long locks = (long) (channelCount - 1) * LOCKSIG_LOCK_BYTES;
        long releasedSignatures = (long) channelCount * SCHNORR_SIGNATURE_BYTES;
        return publicKeys + publicKeyProofs + locks + releasedSignatures;
    }

    private static long blitzBytes(int channelCount) {
        return amhlBytes(channelCount) + lockSigBytes(channelCount);
    }

    private static long shadowPayBytes(int plaintextIntermediaryChannels) {
        long transferCommitment = G1_BYTES;
        long transferOpeningProof = PEDERSEN_OPENING_PROOF_BYTES;
        long releaseChain = lockSigBytes(plaintextIntermediaryChannels);
        long updatedBlindCommitments = 4L * VRSUC_AUTHENTICATED_COMMITMENT_BYTES;
        return transferCommitment + transferOpeningProof + releaseChain + updatedBlindCommitments;
    }
}
