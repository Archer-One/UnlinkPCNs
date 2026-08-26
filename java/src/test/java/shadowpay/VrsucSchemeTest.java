package shadowpay;

import org.junit.Test;

import java.math.BigInteger;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class VrsucSchemeTest {
    @Test
    public void authenticatesRerandomizesAndUpdates() throws Exception {
        VrsucScheme.KeyPair keys = VrsucScheme.keyGen();
        BigInteger domain = VrsucScheme.domain("test-channel");
        VrsucScheme.AuthenticatedCommitment authenticated = VrsucScheme.authCom(
                VrsucScheme.com(new VrsucScheme.State(BigInteger.valueOf(30), domain), BigInteger.ZERO),
                keys.secretKey());

        assertTrue(VrsucScheme.vfAuth(authenticated, keys.verificationKey()));

        VrsucScheme.Rerandomized rerandomized = VrsucScheme.rdmAC(authenticated);
        assertTrue(VrsucScheme.vfAuth(rerandomized.authenticatedCommitment(), keys.verificationKey()));
        assertEquals(authenticated.commitment().state().value(),
                rerandomized.authenticatedCommitment().commitment().state().value());
        assertEquals(authenticated.commitment().version(),
                rerandomized.authenticatedCommitment().commitment().version());

        VrsucScheme.AuthenticatedCommitment valueUpdated = VrsucScheme.updAC(
                rerandomized.authenticatedCommitment(),
                BigInteger.valueOf(7),
                keys.secretKey());
        assertTrue(VrsucScheme.vfUpd(
                rerandomized.authenticatedCommitment(),
                BigInteger.valueOf(7),
                valueUpdated,
                keys.verificationKey()));
        assertFalse(VrsucScheme.vfUpd(
                rerandomized.authenticatedCommitment(),
                BigInteger.valueOf(8),
                valueUpdated,
                keys.verificationKey()));
        assertEquals(BigInteger.valueOf(37), valueUpdated.commitment().state().value());
        assertEquals(BigInteger.ZERO, valueUpdated.commitment().version());

        VrsucScheme.AuthenticatedCommitment versionUpdated = VrsucScheme.vUpdAC(
                valueUpdated,
                BigInteger.valueOf(5),
                keys.secretKey());
        assertTrue(VrsucScheme.vVfUpd(
                valueUpdated,
                BigInteger.valueOf(5),
                versionUpdated,
                keys.verificationKey()));
        assertFalse(VrsucScheme.vVfUpd(
                valueUpdated,
                BigInteger.valueOf(6),
                versionUpdated,
                keys.verificationKey()));
        assertEquals(BigInteger.valueOf(42), versionUpdated.commitment().state().value());
        assertEquals(BigInteger.ONE, versionUpdated.commitment().version());
    }
}
