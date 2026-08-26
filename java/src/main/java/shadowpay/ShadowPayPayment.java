package shadowpay;

import java.math.BigInteger;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import org.aion.tetryon.G2Point;

public final class ShadowPayPayment {
    private ShadowPayPayment() {
    }

    public static Result pay(
            List<String> users,
            List<PublicChannel> publicChannels,
            BlindChannel payerBlindChannel,
            BlindChannel payeeBlindChannel,
            int amount,
            int intermediaryFee) throws Exception {
        if (users.size() < 3) {
            throw new IllegalArgumentException("ShadowPay requires a payer, at least one intermediary, and a payee");
        }
        if (users.size() != publicChannels.size() + 3) {
            throw new IllegalArgumentException(
                    "ShadowPay uses two user-side blind channels plus plaintext intermediary channels");
        }
        if (amount <= 0) {
            throw new IllegalArgumentException("Payment amount must be positive");
        }
        if (intermediaryFee < 0) {
            throw new IllegalArgumentException("Intermediary fee cannot be negative");
        }

        int publicHopCount = publicChannels.size();
        List<BigInteger> publicAmounts = publicAmounts(publicHopCount, amount, intermediaryFee);
        BigInteger payerDebit = BigInteger.valueOf(amount + (long) publicHopCount * intermediaryFee);
        BigInteger payeeCredit = BigInteger.valueOf(amount);
        for (int i = 0; i < publicHopCount; i++) {
            PublicChannel channel = publicChannels.get(i);
            if (!channel.left.equals(users.get(i + 1)) || !channel.right.equals(users.get(i + 2))) {
                throw new IllegalArgumentException("Public channel " + i + " does not match the intermediary path");
            }
            if (channel.leftBalance.compareTo(publicAmounts.get(i)) < 0) {
                throw new IllegalArgumentException("Insufficient public-channel capacity at hop " + i);
            }
        }

        String payer = users.get(0);
        String firstIntermediary = users.get(1);
        String lastIntermediary = users.get(users.size() - 2);
        String payee = users.get(users.size() - 1);
        if (!payerBlindChannel.left.equals(payer) || !payerBlindChannel.right.equals(firstIntermediary)) {
            throw new IllegalArgumentException("Payer blind channel must connect the payer to the first intermediary");
        }
        if (!payeeBlindChannel.left.equals(lastIntermediary) || !payeeBlindChannel.right.equals(payee)) {
            throw new IllegalArgumentException("Payee blind channel must connect the last intermediary to the payee");
        }
        verifyBlindChannel(payerBlindChannel);
        verifyBlindChannel(payeeBlindChannel);

        if (payerBlindChannel.leftState.commitment().state().value().compareTo(payerDebit) < 0) {
            throw new IllegalArgumentException("Insufficient payer-side blind-channel committed balance");
        }
        if (payeeBlindChannel.leftState.commitment().state().value().compareTo(payeeCredit) < 0) {
            throw new IllegalArgumentException("Insufficient payee-side blind-channel committed balance");
        }

        PedersenCommitment.Commitment transfer = PedersenCommitment.commit(BigInteger.valueOf(amount));
        PedersenCommitment.OpeningProof transferWellFormed = PedersenCommitment.proveOpening(
                transfer.point(),
                transfer.value(),
                transfer.blinding(),
                "shadowpay-transfer");
        if (!PedersenCommitment.verifyOpeningProof(transfer.point(), transferWellFormed, "shadowpay-transfer")) {
            throw new IllegalStateException("Transfer commitment proof failed");
        }

        LockSigScheme.Payment releaseChain = null;
        List<LockSigScheme.Signature> releases = Collections.emptyList();
        if (publicHopCount > 0) {
            ArrayList<LockSigScheme.KeyPair> releaseKeys = new ArrayList<>(publicHopCount);
            ArrayList<String> releaseMessages = new ArrayList<>(publicHopCount);
            for (int i = 0; i < publicHopCount; i++) {
                releaseKeys.add(LockSigScheme.keyGen());
                releaseMessages.add("shadowpay-release|hop=" + i + "|amount=" + amount
                        + "|path=" + String.join(">", users));
            }
            releaseChain = LockSigScheme.setup(releaseKeys, releaseMessages);
            releases = LockSigScheme.release(
                    releaseChain,
                    releaseChain.signatures().get(publicHopCount - 1));
            for (int i = 0; i < releases.size(); i++) {
                if (!LockSigScheme.verify(releaseChain.publicKeys().get(i), releaseChain.messages().get(i), releases.get(i))) {
                    throw new IllegalStateException("Release-chain verification failed at hop " + i);
                }
            }
        }

        VrsucScheme.AuthenticatedCommitment updatedPayer = VrsucScheme.updAC(
                payerBlindChannel.leftState,
                payerDebit.negate(),
                payerBlindChannel.vrsucKeys.secretKey());
        VrsucScheme.AuthenticatedCommitment updatedFirstIntermediary = VrsucScheme.updAC(
                payerBlindChannel.rightState,
                payerDebit,
                payerBlindChannel.vrsucKeys.secretKey());
        VrsucScheme.AuthenticatedCommitment updatedLastIntermediary = VrsucScheme.updAC(
                payeeBlindChannel.leftState,
                payeeCredit.negate(),
                payeeBlindChannel.vrsucKeys.secretKey());
        VrsucScheme.AuthenticatedCommitment updatedPayee = VrsucScheme.updAC(
                payeeBlindChannel.rightState,
                payeeCredit,
                payeeBlindChannel.vrsucKeys.secretKey());

        verifyUpdate(payerBlindChannel.leftState, payerDebit.negate(), updatedPayer,
                payerBlindChannel.vrsucKeys.verificationKey(), "payer debit");
        verifyUpdate(payerBlindChannel.rightState, payerDebit, updatedFirstIntermediary,
                payerBlindChannel.vrsucKeys.verificationKey(), "first-intermediary credit");
        verifyUpdate(payeeBlindChannel.leftState, payeeCredit.negate(), updatedLastIntermediary,
                payeeBlindChannel.vrsucKeys.verificationKey(), "last-intermediary debit");
        verifyUpdate(payeeBlindChannel.rightState, payeeCredit, updatedPayee,
                payeeBlindChannel.vrsucKeys.verificationKey(), "payee credit");

        ArrayList<PublicChannel> updatedPublicChannels = new ArrayList<>(publicHopCount);
        for (int i = 0; i < publicHopCount; i++) {
            PublicChannel old = publicChannels.get(i);
            BigInteger value = publicAmounts.get(i);
            updatedPublicChannels.add(new PublicChannel(
                    old.left,
                    old.right,
                    old.leftBalance.subtract(value),
                    old.rightBalance.add(value)));
        }

        BlindChannel updatedPayerBlindChannel = new BlindChannel(
                payerBlindChannel.left,
                payerBlindChannel.right,
                updatedPayer,
                updatedFirstIntermediary,
                payerBlindChannel.version,
                payerBlindChannel.vrsucKeys);
        BlindChannel updatedPayeeBlindChannel = new BlindChannel(
                payeeBlindChannel.left,
                payeeBlindChannel.right,
                updatedLastIntermediary,
                updatedPayee,
                payeeBlindChannel.version,
                payeeBlindChannel.vrsucKeys);

        return new Result(
                publicAmounts,
                payerDebit,
                transfer,
                transferWellFormed,
                releaseChain,
                releases,
                updatedPublicChannels,
                updatedPayerBlindChannel,
                updatedPayeeBlindChannel);
    }

    private static void verifyBlindChannel(BlindChannel blindChannel) throws Exception {
        if (!VrsucScheme.vfAuth(blindChannel.leftState, blindChannel.vrsucKeys.verificationKey())
                || !VrsucScheme.vfAuth(blindChannel.rightState, blindChannel.vrsucKeys.verificationKey())) {
            throw new IllegalArgumentException("Blind-channel V-RSUC state does not verify");
        }
    }

    private static void verifyUpdate(
            VrsucScheme.AuthenticatedCommitment oldState,
            BigInteger delta,
            VrsucScheme.AuthenticatedCommitment newState,
            G2Point verificationKey,
            String label) throws Exception {
        if (!VrsucScheme.vfUpd(oldState, delta, newState, verificationKey)) {
            throw new IllegalStateException("V-RSUC " + label + " update failed verification");
        }
    }

    private static List<BigInteger> publicAmounts(int publicHopCount, int amount, int intermediaryFee) {
        ArrayList<BigInteger> amounts = new ArrayList<>(publicHopCount);
        for (int i = 0; i < publicHopCount; i++) {
            int downstreamPublicIntermediaries = publicHopCount - i - 1;
            amounts.add(BigInteger.valueOf(amount + (long) downstreamPublicIntermediaries * intermediaryFee));
        }
        return Collections.unmodifiableList(amounts);
    }

    public static final class PublicChannel {
        private final String left;
        private final String right;
        private final BigInteger leftBalance;
        private final BigInteger rightBalance;

        public PublicChannel(String left, String right, BigInteger leftBalance, BigInteger rightBalance) {
            this.left = left;
            this.right = right;
            this.leftBalance = leftBalance;
            this.rightBalance = rightBalance;
        }

        public BigInteger leftBalance() {
            return leftBalance;
        }

        public BigInteger rightBalance() {
            return rightBalance;
        }
    }

    public static final class BlindChannel {
        private final String left;
        private final String right;
        private final VrsucScheme.AuthenticatedCommitment leftState;
        private final VrsucScheme.AuthenticatedCommitment rightState;
        private final long version;
        private final VrsucScheme.KeyPair vrsucKeys;

        public static BlindChannel open(String left, String right, BigInteger leftBalance, BigInteger rightBalance)
                throws Exception {
            VrsucScheme.KeyPair keys = VrsucScheme.keyGen();
            BigInteger domain = VrsucScheme.domain(left + "|" + right);
            BigInteger version = BigInteger.ZERO;
            VrsucScheme.AuthenticatedCommitment leftState = VrsucScheme.authCom(
                    VrsucScheme.com(new VrsucScheme.State(leftBalance, domain), version),
                    keys.secretKey());
            VrsucScheme.AuthenticatedCommitment rightState = VrsucScheme.authCom(
                    VrsucScheme.com(new VrsucScheme.State(rightBalance, domain), version),
                    keys.secretKey());
            return new BlindChannel(left, right, leftState, rightState, 0, keys);
        }

        public BlindChannel(
                String left,
                String right,
                VrsucScheme.AuthenticatedCommitment leftState,
                VrsucScheme.AuthenticatedCommitment rightState,
                long version,
                VrsucScheme.KeyPair vrsucKeys) {
            this.left = left;
            this.right = right;
            this.leftState = leftState;
            this.rightState = rightState;
            this.version = version;
            this.vrsucKeys = vrsucKeys;
        }

        public VrsucScheme.AuthenticatedCommitment leftState() {
            return leftState;
        }

        public VrsucScheme.AuthenticatedCommitment rightState() {
            return rightState;
        }

        public long version() {
            return version;
        }

        public VrsucScheme.KeyPair vrsucKeys() {
            return vrsucKeys;
        }
    }

    public static final class Result {
        private final List<BigInteger> publicAmounts;
        private final BigInteger payerDebit;
        private final PedersenCommitment.Commitment transferCommitment;
        private final PedersenCommitment.OpeningProof transferWellFormedProof;
        private final LockSigScheme.Payment releaseChain;
        private final List<LockSigScheme.Signature> releaseSignatures;
        private final List<PublicChannel> updatedPublicChannels;
        private final BlindChannel updatedPayerBlindChannel;
        private final BlindChannel updatedPayeeBlindChannel;

        private Result(
                List<BigInteger> publicAmounts,
                BigInteger payerDebit,
                PedersenCommitment.Commitment transferCommitment,
                PedersenCommitment.OpeningProof transferWellFormedProof,
                LockSigScheme.Payment releaseChain,
                List<LockSigScheme.Signature> releaseSignatures,
                List<PublicChannel> updatedPublicChannels,
                BlindChannel updatedPayerBlindChannel,
                BlindChannel updatedPayeeBlindChannel) {
            this.publicAmounts = publicAmounts;
            this.payerDebit = payerDebit;
            this.transferCommitment = transferCommitment;
            this.transferWellFormedProof = transferWellFormedProof;
            this.releaseChain = releaseChain;
            this.releaseSignatures = Collections.unmodifiableList(new ArrayList<>(releaseSignatures));
            this.updatedPublicChannels = Collections.unmodifiableList(new ArrayList<>(updatedPublicChannels));
            this.updatedPayerBlindChannel = updatedPayerBlindChannel;
            this.updatedPayeeBlindChannel = updatedPayeeBlindChannel;
        }

        public List<BigInteger> publicAmounts() {
            return publicAmounts;
        }

        public BigInteger payerDebit() {
            return payerDebit;
        }

        public PedersenCommitment.Commitment transferCommitment() {
            return transferCommitment;
        }

        public PedersenCommitment.OpeningProof transferWellFormedProof() {
            return transferWellFormedProof;
        }

        public LockSigScheme.Payment releaseChain() {
            return releaseChain;
        }

        public List<LockSigScheme.Signature> releaseSignatures() {
            return releaseSignatures;
        }

        public List<PublicChannel> updatedPublicChannels() {
            return updatedPublicChannels;
        }

        public BlindChannel updatedPayerBlindChannel() {
            return updatedPayerBlindChannel;
        }

        public BlindChannel updatedPayeeBlindChannel() {
            return updatedPayeeBlindChannel;
        }

        public BlindChannel updatedBlindChannel() {
            return updatedPayeeBlindChannel;
        }
    }
}
