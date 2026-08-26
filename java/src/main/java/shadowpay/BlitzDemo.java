package shadowpay;

import java.math.BigInteger;
import java.util.Arrays;
import java.util.List;

public final class BlitzDemo {
    private BlitzDemo() {
    }

    public static void main(String[] args) throws Exception {
        List<String> users = Arrays.asList("Alice", "Bob", "Carol", "Dave");
        List<BlitzSuccessPayment.Channel> channels = Arrays.asList(
                new BlitzSuccessPayment.Channel("Alice", "Bob", BigInteger.valueOf(50), BigInteger.valueOf(10)),
                new BlitzSuccessPayment.Channel("Bob", "Carol", BigInteger.valueOf(40), BigInteger.valueOf(10)),
                new BlitzSuccessPayment.Channel("Carol", "Dave", BigInteger.valueOf(40), BigInteger.valueOf(10)));

        BlitzSuccessPayment.Result result = BlitzSuccessPayment.pay(
                users,
                channels,
                BigInteger.TEN,
                BigInteger.ONE,
                30,
                5);

        System.out.println("Blitz success-path demo ok");
        System.out.println("amounts = " + result.perChannelAmounts());
        System.out.println("timeouts = " + result.timeouts());
        System.out.println("Alice->Bob left balance = " + result.updatedChannels().get(0).leftBalance());
        System.out.println("Carol->Dave right balance = " + result.updatedChannels().get(2).rightBalance());
    }
}
