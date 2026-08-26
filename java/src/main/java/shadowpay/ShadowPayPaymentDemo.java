package shadowpay;

import java.math.BigInteger;
import java.util.Arrays;
import java.util.List;

public final class ShadowPayPaymentDemo {
    private ShadowPayPaymentDemo() {
    }

    public static void main(String[] args) throws Exception {
        List<String> users = Arrays.asList("Alice", "Bob", "Carol", "Dave");
        List<ShadowPayPayment.PublicChannel> publicChannels = Arrays.asList(
                new ShadowPayPayment.PublicChannel("Bob", "Carol", BigInteger.valueOf(40), BigInteger.valueOf(10)));
        ShadowPayPayment.BlindChannel payerBlindChannel = ShadowPayPayment.BlindChannel.open(
                "Alice",
                "Bob",
                BigInteger.valueOf(50),
                BigInteger.valueOf(10));
        ShadowPayPayment.BlindChannel payeeBlindChannel = ShadowPayPayment.BlindChannel.open(
                "Carol",
                "Dave",
                BigInteger.valueOf(40),
                BigInteger.valueOf(10));

        ShadowPayPayment.Result result = ShadowPayPayment.pay(
                users, publicChannels, payerBlindChannel, payeeBlindChannel, 10, 1);

        System.out.println("UnlinkPCN payment demo ok");
        System.out.println("public amounts = " + result.publicAmounts());
        System.out.println("payer debit = " + result.payerDebit());
        System.out.println("Bob->Carol left balance = " + result.updatedPublicChannels().get(0).leftBalance());
        System.out.println("payer-side blind left committed value = "
                + result.updatedPayerBlindChannel().leftState().commitment().state().value());
        System.out.println("payee-side blind right committed value = "
                + result.updatedPayeeBlindChannel().rightState().commitment().state().value());
    }
}
