package shadowpay;

import java.math.BigInteger;
import java.util.List;

public final class AmhlDemo {
    private AmhlDemo() {
    }

    public static void main(String[] args) throws Exception {
        AmhlScheme.Setup setup = AmhlScheme.setup(4);
        if (!AmhlScheme.verifySetup(setup)) {
            throw new IllegalStateException("AMHL setup verification failed");
        }

        List<BigInteger> openings = AmhlScheme.release(setup, setup.openings().get(setup.openings().size() - 1));
        for (int i = 0; i < openings.size(); i++) {
            if (!AmhlScheme.verifyOpening(setup.locks().get(i), openings.get(i))) {
                throw new IllegalStateException("AMHL opening verification failed at channel " + i);
            }
        }

        System.out.println("AMHL demo ok");
        System.out.println("channels = " + setup.locks().size());
        System.out.println("offset proofs = " + setup.offsetProofs().size());
        System.out.println("released openings = " + openings.size());
    }
}
