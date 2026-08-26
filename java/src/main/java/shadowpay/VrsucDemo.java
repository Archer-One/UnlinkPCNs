package shadowpay;

import java.math.BigInteger;

public final class VrsucDemo {
    private VrsucDemo() {
    }

    public static void main(String[] args) throws Exception {
        VrsucScheme.KeyPair keyPair = VrsucScheme.keyGen();
        BigInteger domain = VrsucScheme.domain("blind-channel:Alice:Bob");
        VrsucScheme.Commitment commitment = VrsucScheme.com(
                new VrsucScheme.State(BigInteger.valueOf(40), domain),
                BigInteger.ZERO);
        VrsucScheme.AuthenticatedCommitment authenticated = VrsucScheme.authCom(commitment, keyPair.secretKey());

        if (!VrsucScheme.vfAuth(authenticated, keyPair.verificationKey())) {
            boolean[] equations = VrsucScheme.authEquationResults(
                    authenticated.commitment().point(),
                    authenticated.signature(),
                    keyPair.verificationKey());
            throw new IllegalStateException("V-RSUC authentication did not verify: "
                    + equations[0] + "," + equations[1] + "," + equations[2]);
        }

        VrsucScheme.Rerandomized rerandomized = VrsucScheme.rdmAC(authenticated);
        if (!VrsucScheme.vfAuth(rerandomized.authenticatedCommitment(), keyPair.verificationKey())) {
            throw new IllegalStateException("V-RSUC rerandomization did not verify");
        }

        VrsucScheme.AuthenticatedCommitment valueUpdated = VrsucScheme.updAC(
                rerandomized.authenticatedCommitment(),
                BigInteger.TEN,
                keyPair.secretKey());
        if (!VrsucScheme.vfUpd(
                rerandomized.authenticatedCommitment(),
                BigInteger.TEN,
                valueUpdated,
                keyPair.verificationKey())) {
            throw new IllegalStateException("V-RSUC value update did not verify");
        }

        VrsucScheme.AuthenticatedCommitment versionUpdated = VrsucScheme.vUpdAC(
                valueUpdated,
                BigInteger.ONE.negate(),
                keyPair.secretKey());
        if (!VrsucScheme.vVfUpd(
                valueUpdated,
                BigInteger.ONE.negate(),
                versionUpdated,
                keyPair.verificationKey())) {
            throw new IllegalStateException("V-RSUC versioned update did not verify");
        }

        System.out.println("V-RSUC demo ok");
        System.out.println("value after updates = " + versionUpdated.commitment().state().value());
        System.out.println("version after updates = " + versionUpdated.commitment().version());
    }
}
