package shadowpay;

import java.math.BigInteger;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

public final class BlitzSuccessPayment {
    private BlitzSuccessPayment() {
    }

    public static Result pay(
            List<String> users,
            List<Channel> channels,
            BigInteger amount,
            BigInteger intermediaryFee,
            long startTimeout,
            long timeoutDelta) throws Exception {
        validateInputs(users, channels, amount, intermediaryFee, startTimeout, timeoutDelta);

        int channelCount = channels.size();
        List<BigInteger> perChannelAmounts = perChannelAmounts(channelCount, amount, intermediaryFee);
        for (int i = 0; i < channelCount; i++) {
            if (channels.get(i).leftBalance.compareTo(perChannelAmounts.get(i)) < 0) {
                throw new IllegalArgumentException("Insufficient left-side capacity in channel " + i);
            }
        }

        List<Long> timeouts = timeouts(channelCount, startTimeout, timeoutDelta);
        for (int i = 0; i < timeouts.size() - 1; i++) {
            if (timeouts.get(i + 1) != timeouts.get(i) - timeoutDelta) {
                throw new IllegalStateException("Timeout schedule is not strictly decreasing at channel " + i);
            }
        }

        AmhlScheme.Setup amhl = AmhlScheme.setup(channelCount);
        if (!AmhlScheme.verifySetup(amhl)) {
            throw new IllegalStateException("AMHL lock chain failed setup verification");
        }

        ArrayList<LockSigScheme.KeyPair> keys = new ArrayList<>(channelCount);
        ArrayList<String> messages = new ArrayList<>(channelCount);
        for (int i = 0; i < channelCount; i++) {
            keys.add(LockSigScheme.keyGen());
            messages.add(paymentMessage(users.get(i), users.get(i + 1), perChannelAmounts.get(i), timeouts.get(i), i));
        }

        LockSigScheme.Payment lockSigPayment = LockSigScheme.setup(keys, messages);
        for (int i = 0; i < lockSigPayment.locks().size(); i++) {
            boolean ok = LockSigScheme.verifyLock(
                    lockSigPayment.locks().get(i),
                    lockSigPayment.signatures().get(i),
                    lockSigPayment.signatures().get(i + 1));
            if (!ok) {
                throw new IllegalStateException("LockSig aggregate lock failed verification at channel " + i);
            }
        }

        List<BigInteger> openings = AmhlScheme.release(amhl, amhl.openings().get(channelCount - 1));
        for (int i = 0; i < channelCount; i++) {
            if (!AmhlScheme.verifyOpening(amhl.locks().get(i), openings.get(i))) {
                throw new IllegalStateException("AMHL opening failed verification at channel " + i);
            }
        }

        List<LockSigScheme.Signature> signatures = LockSigScheme.release(
                lockSigPayment,
                lockSigPayment.signatures().get(channelCount - 1));

        ArrayList<Channel> updatedChannels = new ArrayList<>(channelCount);
        for (int i = 0; i < channelCount; i++) {
            Channel old = channels.get(i);
            BigInteger value = perChannelAmounts.get(i);
            updatedChannels.add(new Channel(
                    old.left,
                    old.right,
                    old.leftBalance.subtract(value),
                    old.rightBalance.add(value)));
        }

        return new Result(perChannelAmounts, timeouts, amhl, openings, lockSigPayment, signatures, updatedChannels);
    }

    private static void validateInputs(
            List<String> users,
            List<Channel> channels,
            BigInteger amount,
            BigInteger intermediaryFee,
            long startTimeout,
            long timeoutDelta) {
        if (users == null || channels == null || users.size() != channels.size() + 1) {
            throw new IllegalArgumentException("A path with n users needs n-1 channels");
        }
        if (channels.isEmpty()) {
            throw new IllegalArgumentException("A payment path needs at least one channel");
        }
        if (amount == null || amount.signum() <= 0) {
            throw new IllegalArgumentException("Payment amount must be positive");
        }
        if (intermediaryFee == null || intermediaryFee.signum() < 0) {
            throw new IllegalArgumentException("Intermediary fee cannot be negative");
        }
        if (timeoutDelta <= 0 || startTimeout <= timeoutDelta * (channels.size() - 1L)) {
            throw new IllegalArgumentException("Timeouts must remain positive and decrease by timeoutDelta");
        }
        for (int i = 0; i < channels.size(); i++) {
            Channel channel = channels.get(i);
            if (!channel.left.equals(users.get(i)) || !channel.right.equals(users.get(i + 1))) {
                throw new IllegalArgumentException("Channel " + i + " does not match the user path");
            }
        }
    }

    private static List<BigInteger> perChannelAmounts(int channelCount, BigInteger amount, BigInteger fee) {
        ArrayList<BigInteger> amounts = new ArrayList<>(channelCount);
        for (int i = 0; i < channelCount; i++) {
            int downstreamIntermediaries = channelCount - i - 1;
            amounts.add(amount.add(fee.multiply(BigInteger.valueOf(downstreamIntermediaries))));
        }
        return Collections.unmodifiableList(amounts);
    }

    private static List<Long> timeouts(int channelCount, long startTimeout, long timeoutDelta) {
        ArrayList<Long> timeouts = new ArrayList<>(channelCount);
        for (int i = 0; i < channelCount; i++) {
            timeouts.add(startTimeout - timeoutDelta * i);
        }
        return Collections.unmodifiableList(timeouts);
    }

    private static String paymentMessage(String left, String right, BigInteger amount, long timeout, int index) {
        return "channel=" + index + "|left=" + left + "|right=" + right + "|amount=" + amount + "|timeout=" + timeout;
    }

    public static final class Channel {
        private final String left;
        private final String right;
        private final BigInteger leftBalance;
        private final BigInteger rightBalance;

        public Channel(String left, String right, BigInteger leftBalance, BigInteger rightBalance) {
            if (leftBalance.signum() < 0 || rightBalance.signum() < 0) {
                throw new IllegalArgumentException("Channel balances cannot be negative");
            }
            this.left = left;
            this.right = right;
            this.leftBalance = leftBalance;
            this.rightBalance = rightBalance;
        }

        public String left() {
            return left;
        }

        public String right() {
            return right;
        }

        public BigInteger leftBalance() {
            return leftBalance;
        }

        public BigInteger rightBalance() {
            return rightBalance;
        }
    }

    public static final class Result {
        private final List<BigInteger> perChannelAmounts;
        private final List<Long> timeouts;
        private final AmhlScheme.Setup amhlSetup;
        private final List<BigInteger> amhlOpenings;
        private final LockSigScheme.Payment lockSigPayment;
        private final List<LockSigScheme.Signature> lockSigSignatures;
        private final List<Channel> updatedChannels;

        private Result(
                List<BigInteger> perChannelAmounts,
                List<Long> timeouts,
                AmhlScheme.Setup amhlSetup,
                List<BigInteger> amhlOpenings,
                LockSigScheme.Payment lockSigPayment,
                List<LockSigScheme.Signature> lockSigSignatures,
                List<Channel> updatedChannels) {
            this.perChannelAmounts = perChannelAmounts;
            this.timeouts = timeouts;
            this.amhlSetup = amhlSetup;
            this.amhlOpenings = amhlOpenings;
            this.lockSigPayment = lockSigPayment;
            this.lockSigSignatures = lockSigSignatures;
            this.updatedChannels = Collections.unmodifiableList(new ArrayList<>(updatedChannels));
        }

        public List<BigInteger> perChannelAmounts() {
            return perChannelAmounts;
        }

        public List<Long> timeouts() {
            return timeouts;
        }

        public AmhlScheme.Setup amhlSetup() {
            return amhlSetup;
        }

        public List<BigInteger> amhlOpenings() {
            return amhlOpenings;
        }

        public LockSigScheme.Payment lockSigPayment() {
            return lockSigPayment;
        }

        public List<LockSigScheme.Signature> lockSigSignatures() {
            return lockSigSignatures;
        }

        public List<Channel> updatedChannels() {
            return updatedChannels;
        }
    }
}
