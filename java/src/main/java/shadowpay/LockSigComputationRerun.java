package shadowpay;

import java.io.BufferedWriter;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;

public final class LockSigComputationRerun {
    private static final String SCHEME = System.getProperty("shadowpay.schemeName", "LSBF");
    private static final int MIN_INTERMEDIARIES = 1;
    private static final int MAX_INTERMEDIARIES = 10;
    private static final int PAYMENT_COUNT = Integer.getInteger("shadowpay.payments", 5000);
    private static final int ROUNDS = Integer.getInteger("shadowpay.rounds", 10);
    private static final int WARMUP_PAYMENTS = Integer.getInteger("shadowpay.warmupPayments", 300);

    private static volatile Object blackhole;

    private LockSigComputationRerun() {
    }

    public static void main(String[] args) throws Exception {
        Path rawPath = Paths.get(args.length > 0 ? args[0] : "results/csv/locksig_rerun_raw.csv");
        Path summaryPath = Paths.get(args.length > 1 ? args[1] : "results/csv/locksig_rerun_summary.csv");
        Files.createDirectories(rawPath.getParent());
        ArrayList<Row> rows = new ArrayList<>();

        for (int intermediaries = MIN_INTERMEDIARIES; intermediaries <= MAX_INTERMEDIARIES; intermediaries++) {
            int hops = intermediaries + 1;
            for (int i = 0; i < WARMUP_PAYMENTS; i++) {
                blackhole = runLsbf(hops);
            }
            for (int round = 1; round <= ROUNDS; round++) {
                double[] perPayment = new double[PAYMENT_COUNT];
                long totalNs = 0L;
                for (int i = 0; i < PAYMENT_COUNT; i++) {
                    long start = System.nanoTime();
                    blackhole = runLsbf(hops);
                    long elapsedNs = System.nanoTime() - start;
                    totalNs += elapsedNs;
                    perPayment[i] = elapsedNs / 1_000_000.0;
                }
                double totalMs = totalNs / 1_000_000.0;
                rows.add(new Row(intermediaries, hops, PAYMENT_COUNT, totalMs,
                        totalMs / PAYMENT_COUNT, std(perPayment), round));
            }
        }

        writeRaw(rawPath, rows);
        writeSummary(summaryPath, rows);
        if (blackhole == null) {
            throw new IllegalStateException("blackhole was not updated");
        }
    }

    private static Object runLsbf(int hops) throws Exception {
        ArrayList<LockSigScheme.KeyPair> keys = new ArrayList<>(hops);
        ArrayList<String> messages = new ArrayList<>(hops);
        for (int i = 0; i < hops; i++) {
            keys.add(LockSigScheme.keyGen());
            messages.add("lsbf|hops=" + hops + "|channel=" + i);
        }
        LockSigScheme.Payment payment = LockSigScheme.setup(keys, messages);
        List<LockSigScheme.Signature> signatures = LockSigScheme.release(payment, payment.signatures().get(hops - 1));
        for (int i = 0; i < hops; i++) {
            if (!LockSigScheme.verify(payment.publicKeys().get(i), payment.messages().get(i), signatures.get(i))) {
                throw new IllegalStateException("LSBF signature verification failed");
            }
        }
        return signatures;
    }

    private static void writeRaw(Path path, List<Row> rows) throws Exception {
        try (BufferedWriter out = Files.newBufferedWriter(path, StandardCharsets.UTF_8)) {
            out.write("scheme,intermediary_count,hop_count,payment_count,total_time_ms,avg_time_ms_per_payment,std_time_ms_per_payment,round\n");
            for (Row row : rows) {
                out.write(String.format("%s,%d,%d,%d,%.6f,%.9f,%.9f,%d%n",
                        SCHEME, row.intermediaries, row.hops, row.paymentCount,
                        row.totalMs, row.avgMs, row.stdMs, row.round));
            }
        }
    }

    private static void writeSummary(Path path, List<Row> rows) throws Exception {
        try (BufferedWriter out = Files.newBufferedWriter(path, StandardCharsets.UTF_8)) {
            out.write("scheme,intermediary_count,hop_count,payment_count,mean_total_time_ms,std_total_time_ms,mean_avg_time_ms_per_payment,std_avg_time_ms_per_payment\n");
            for (int intermediaries = MIN_INTERMEDIARIES; intermediaries <= MAX_INTERMEDIARIES; intermediaries++) {
                ArrayList<Double> total = new ArrayList<>();
                ArrayList<Double> avg = new ArrayList<>();
                int paymentCount = PAYMENT_COUNT;
                for (Row row : rows) {
                    if (row.intermediaries == intermediaries) {
                        total.add(row.totalMs);
                        avg.add(row.avgMs);
                        paymentCount = row.paymentCount;
                    }
                }
                out.write(String.format("%s,%d,%d,%d,%.6f,%.6f,%.9f,%.9f%n",
                        SCHEME, intermediaries, intermediaries + 1, paymentCount,
                        mean(total), std(total), mean(avg), std(avg)));
            }
        }
    }

    private static double mean(List<Double> values) {
        double sum = 0.0;
        for (double value : values) {
            sum += value;
        }
        return values.isEmpty() ? 0.0 : sum / values.size();
    }

    private static double std(List<Double> values) {
        double[] array = new double[values.size()];
        for (int i = 0; i < values.size(); i++) {
            array[i] = values.get(i);
        }
        return std(array);
    }

    private static double std(double[] values) {
        if (values.length < 2) {
            return 0.0;
        }
        double mean = 0.0;
        for (double value : values) {
            mean += value;
        }
        mean /= values.length;
        double sum = 0.0;
        for (double value : values) {
            double d = value - mean;
            sum += d * d;
        }
        return Math.sqrt(sum / (values.length - 1));
    }

    private static final class Row {
        private final int intermediaries;
        private final int hops;
        private final int paymentCount;
        private final double totalMs;
        private final double avgMs;
        private final double stdMs;
        private final int round;

        private Row(int intermediaries, int hops, int paymentCount, double totalMs,
                    double avgMs, double stdMs, int round) {
            this.intermediaries = intermediaries;
            this.hops = hops;
            this.paymentCount = paymentCount;
            this.totalMs = totalMs;
            this.avgMs = avgMs;
            this.stdMs = stdMs;
            this.round = round;
        }
    }
}
