package shadowpay;

import org.aion.tetryon.G1;
import org.aion.tetryon.G1Point;
import org.aion.tetryon.Pairing;

import java.math.BigInteger;
import java.util.Arrays;
import java.util.List;

public final class ShadowPayDemo {
    private ShadowPayDemo() {
    }

    public static void main(String[] args) throws Exception {
        G1Point generator = Pairing.P1();
        G1Point doubled = G1.add(generator, generator);
        G1Point multiplied = G1.mul(generator, BigInteger.valueOf(2));

        if (!doubled.equals(multiplied)) {
            throw new IllegalStateException("BN128 G1 add/mul consistency check failed");
        }

        List<String> users = Arrays.asList("Alice", "Bob", "Carol", "Dave");
        List<BlitzSuccessPayment.Channel> channels = Arrays.asList(
                new BlitzSuccessPayment.Channel("Alice", "Bob", BigInteger.valueOf(50), BigInteger.valueOf(10)),
                new BlitzSuccessPayment.Channel("Bob", "Carol", BigInteger.valueOf(40), BigInteger.valueOf(10)),
                new BlitzSuccessPayment.Channel("Carol", "Dave", BigInteger.valueOf(40), BigInteger.valueOf(10)));

        BlitzSuccessPayment.Result result = BlitzSuccessPayment.pay(
                users,
                channels,
                BigInteger.valueOf(10),
                BigInteger.ONE,
                30,
                5);

        ShadowPayPayment.Result shadowPay = ShadowPayPayment.pay(
                users,
                Arrays.asList(
                        new ShadowPayPayment.PublicChannel("Bob", "Carol", BigInteger.valueOf(40), BigInteger.valueOf(10))),
                ShadowPayPayment.BlindChannel.open(
                        "Alice",
                        "Bob",
                        BigInteger.valueOf(50),
                        BigInteger.valueOf(10)),
                ShadowPayPayment.BlindChannel.open(
                        "Carol",
                        "Dave",
                        BigInteger.valueOf(40),
                        BigInteger.valueOf(10)),
                10,
                1);

        System.out.println("UnlinkPCN BN128 demo ok");
        System.out.println("2 * G1 = (" + doubled.x + ", " + doubled.y + ")");
        System.out.println("Blitz success-path amounts = " + result.perChannelAmounts());
        System.out.println("Updated Alice->Bob left balance = " + result.updatedChannels().get(0).leftBalance());
        System.out.println("UnlinkPCN public-path amounts = " + shadowPay.publicAmounts());
        System.out.println("UnlinkPCN payer debit = " + shadowPay.payerDebit());
        System.out.println("UnlinkPCN payee blind-channel version = " + shadowPay.updatedPayeeBlindChannel().version());
    }
}
