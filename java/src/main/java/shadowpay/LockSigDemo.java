package shadowpay;

import java.util.Arrays;
import java.util.List;

public final class LockSigDemo {
    private LockSigDemo() {
    }

    public static void main(String[] args) throws Exception {
        List<LockSigScheme.KeyPair> keys = Arrays.asList(
                LockSigScheme.keyGen(),
                LockSigScheme.keyGen(),
                LockSigScheme.keyGen());
        List<String> messages = Arrays.asList(
                "Alice pays Bob",
                "Bob pays Carol",
                "Carol pays Dave");

        LockSigScheme.Payment payment = LockSigScheme.setup(keys, messages);
        for (int i = 0; i < payment.locks().size(); i++) {
            if (!LockSigScheme.verifyLock(
                    payment.locks().get(i),
                    payment.signatures().get(i),
                    payment.signatures().get(i + 1))) {
                throw new IllegalStateException("Lock verification failed at channel " + i);
            }
        }

        List<LockSigScheme.Signature> signatures = LockSigScheme.release(
                payment,
                payment.signatures().get(payment.signatures().size() - 1));
        for (int i = 0; i < signatures.size(); i++) {
            if (!LockSigScheme.verify(payment.publicKeys().get(i), payment.messages().get(i), signatures.get(i))) {
                throw new IllegalStateException("Signature verification failed at channel " + i);
            }
        }

        System.out.println("LockSig demo ok");
        System.out.println("messages = " + payment.messages().size());
        System.out.println("locks = " + payment.locks().size());
        System.out.println("released signatures = " + signatures.size());
    }
}
