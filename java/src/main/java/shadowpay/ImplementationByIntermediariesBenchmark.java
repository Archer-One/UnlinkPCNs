package shadowpay;

import org.aion.tetryon.G1Point;
import org.web3j.abi.FunctionEncoder;
import org.web3j.abi.FunctionReturnDecoder;
import org.web3j.abi.TypeReference;
import org.web3j.abi.datatypes.Address;
import org.web3j.abi.datatypes.DynamicBytes;
import org.web3j.abi.datatypes.Function;
import org.web3j.abi.datatypes.Type;
import org.web3j.abi.datatypes.generated.Bytes32;
import org.web3j.abi.datatypes.generated.StaticArray2;
import org.web3j.abi.datatypes.generated.StaticArray4;
import org.web3j.abi.datatypes.generated.Uint256;
import org.web3j.crypto.Credentials;
import org.web3j.crypto.RawTransaction;
import org.web3j.crypto.Sign;
import org.web3j.crypto.TransactionEncoder;
import org.web3j.protocol.Web3j;
import org.web3j.protocol.core.DefaultBlockParameterName;
import org.web3j.protocol.core.methods.request.Transaction;
import org.web3j.protocol.core.methods.response.EthCall;
import org.web3j.protocol.core.methods.response.EthGetTransactionCount;
import org.web3j.protocol.core.methods.response.EthGetTransactionReceipt;
import org.web3j.protocol.core.methods.response.EthSendTransaction;
import org.web3j.protocol.core.methods.response.TransactionReceipt;
import org.web3j.protocol.http.HttpService;
import org.web3j.utils.Numeric;

import java.io.BufferedWriter;
import java.io.IOException;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

public final class ImplementationByIntermediariesBenchmark {
    private static final String[] SCHEMES = schemes();
    private static final int MIN_INTERMEDIARIES = Integer.getInteger("shadowpay.minIntermediaries", 1);
    private static final int MAX_INTERMEDIARIES = Integer.getInteger("shadowpay.maxIntermediaries", 6);
    private static final int PAYMENT_COUNT = Integer.getInteger("shadowpay.payments", 1000);
    private static final int OFFCHAIN_ROUNDS = Integer.getInteger("shadowpay.offchainRounds", 5);
    private static final int GAS_ROUNDS = Integer.getInteger("shadowpay.gasRounds", 3);
    private static final int WARMUP_PAYMENTS = Integer.getInteger("shadowpay.warmupPayments", 50);
    private static final int INTERMEDIARY_FEE = Integer.getInteger("shadowpay.intermediaryFee", 1);
    private static final boolean SKIP_GAS = Boolean.getBoolean("shadowpay.skipGas");
    private static final boolean SKIP_OFFCHAIN = Boolean.getBoolean("shadowpay.skipOffchain");
    private static final boolean SKIP_COMMUNICATION = Boolean.getBoolean("shadowpay.skipCommunication");
    private static final boolean SKIP_COMPUTATION = Boolean.getBoolean("shadowpay.skipComputation");
    private static final String GANACHE_URL = System.getProperty("shadowpay.ganacheUrl", "http://127.0.0.1:7545");
    private static final String ACCOUNTS_FILE = System.getProperty("shadowpay.accountsFile", "java/paper/users.txt");
    private static final BigInteger GAS_PRICE = BigInteger.valueOf(20_000_000_000L);
    private static final BigInteger DEPLOY_GAS_LIMIT = BigInteger.valueOf(6_000_000);
    private static final BigInteger CALL_GAS_LIMIT = BigInteger.valueOf(1_000_000);
    private static final BigInteger AUTHORIZATION_GAS_LIMIT = BigInteger.valueOf(1_500_000);

    private static final int SCALAR_BYTES = 32;
    private static final int G1_BYTES = 64;
    private static final int G2_BYTES = 128;
    private static final int SCALAR_PROOF_BYTES = G1_BYTES + SCALAR_BYTES;
    private static final int SCHNORR_SIGNATURE_BYTES = G1_BYTES + SCALAR_BYTES;
    private static final int LOCKSIG_LOCK_BYTES = G1_BYTES + SCALAR_BYTES;
    private static final int PEDERSEN_OPENING_PROOF_BYTES = G1_BYTES + 2 * SCALAR_BYTES;
    private static final int VRSUC_SIGNATURE_BYTES = 3 * G1_BYTES + G2_BYTES;
    private static final int VRSUC_AUTHENTICATED_COMMITMENT_BYTES = G1_BYTES + VRSUC_SIGNATURE_BYTES;

    private static volatile Object blackhole;

    private ImplementationByIntermediariesBenchmark() {
    }

    private static String[] schemes() {
        String configured = System.getProperty("shadowpay.schemes", "AMHL,LSBF,Blitz,UnlinkPCN");
        ArrayList<String> schemes = new ArrayList<>();
        for (String raw : configured.split(",")) {
            String scheme = raw.trim();
            if (!scheme.isEmpty()) {
                schemes.add(normalizeScheme(scheme));
            }
        }
        if (schemes.isEmpty()) {
            throw new IllegalArgumentException("shadowpay.schemes must include at least one scheme");
        }
        return schemes.toArray(new String[0]);
    }

    private static String normalizeScheme(String scheme) {
        return "ShadowPay".equals(scheme) ? "UnlinkPCN" : scheme;
    }

    public static void main(String[] args) throws Exception {
        Path resultsDir = Paths.get(args.length > 0 ? args[0] : "results/csv");
        Files.createDirectories(resultsDir);
        if (MIN_INTERMEDIARIES < 1 || MAX_INTERMEDIARIES < MIN_INTERMEDIARIES) {
            throw new IllegalArgumentException("Invalid intermediary range: "
                    + MIN_INTERMEDIARIES + ".." + MAX_INTERMEDIARIES);
        }
        if (!SKIP_OFFCHAIN && !SKIP_COMMUNICATION) {
            writeCommunication(resultsDir);
        }
        if (!SKIP_OFFCHAIN && !SKIP_COMPUTATION) {
            writeComputation(resultsDir);
        }
        if (!SKIP_GAS) {
            writeGas(resultsDir, args.length > 1 ? Paths.get(args[1]) : Paths.get("build/contracts/ShadowPayChannels.bin"));
        }
    }

    private static void writeCommunication(Path resultsDir) throws IOException {
        ArrayList<CommunicationRow> raw = new ArrayList<>();
        for (int round = 1; round <= OFFCHAIN_ROUNDS; round++) {
            for (String scheme : SCHEMES) {
                for (int intermediaries = MIN_INTERMEDIARIES; intermediaries <= MAX_INTERMEDIARIES; intermediaries++) {
                    int hops = intermediaries + 1;
                    long perPayment = communicationBytes(scheme, hops);
                    raw.add(new CommunicationRow(scheme, intermediaries, hops, PAYMENT_COUNT,
                            perPayment * PAYMENT_COUNT, perPayment, 0.0, round));
                }
            }
        }
        writeCommunicationRaw(resultsDir.resolve("communication_by_intermediaries.csv"), raw);
        writeCommunicationSummary(resultsDir.resolve("communication_by_intermediaries_summary.csv"), raw);
    }

    private static void writeComputation(Path resultsDir) throws Exception {
        ArrayList<ComputationRow> raw = new ArrayList<>();
        for (String scheme : SCHEMES) {
            for (int intermediaries = MIN_INTERMEDIARIES; intermediaries <= MAX_INTERMEDIARIES; intermediaries++) {
                int hops = intermediaries + 1;
                Runner runner = runner(scheme, hops);
                warmup(runner);
                for (int round = 1; round <= OFFCHAIN_ROUNDS; round++) {
                    double[] perPayment = new double[PAYMENT_COUNT];
                    double total = 0.0;
                    for (int i = 0; i < PAYMENT_COUNT; i++) {
                        long start = System.nanoTime();
                        blackhole = runner.run();
                        double elapsed = (System.nanoTime() - start) / 1_000_000.0;
                        perPayment[i] = elapsed;
                        total += elapsed;
                    }
                    raw.add(new ComputationRow(scheme, intermediaries, hops, PAYMENT_COUNT,
                            total, total / PAYMENT_COUNT, std(perPayment), round));
                }
            }
        }
        writeComputationRaw(resultsDir.resolve("computation_by_intermediaries.csv"), raw);
        writeComputationSummary(resultsDir.resolve("computation_by_intermediaries_summary.csv"), raw);
    }

    private static void writeGas(Path resultsDir, Path binPath) throws Exception {
        String bytecode = Files.readString(binPath, StandardCharsets.UTF_8).trim();
        if (!bytecode.startsWith("0x")) {
            bytecode = "0x" + bytecode;
        }
        List<Account> accounts = readAccounts(Paths.get(ACCOUNTS_FILE));
        if (accounts.size() < 2) {
            throw new IllegalStateException("Need at least two Ganache accounts in " + ACCOUNTS_FILE);
        }
        ArrayList<GasRow> raw = new ArrayList<>();
        Web3j web3j = Web3j.build(new HttpService(GANACHE_URL));
        try {
            long chainId = chainId(web3j);
            Credentials deployer = accounts.get(0).credentials;
            for (int round = 1; round <= GAS_ROUNDS; round++) {
                TransactionReceipt deployReceipt = sendRaw(web3j, chainId, deployer, null, bytecode, DEPLOY_GAS_LIMIT);
                String contract = deployReceipt.getContractAddress();
                int base = round * 100_000;
                for (String scheme : SCHEMES) {
                    for (int intermediaries = MIN_INTERMEDIARIES; intermediaries <= MAX_INTERMEDIARIES; intermediaries++) {
                        int hops = intermediaries + 1;
                        GasReport report = "UnlinkPCN".equals(scheme)
                                ? runShadowPayGas(web3j, chainId, deployer, contract, accounts, base + schemeOffset(scheme) + intermediaries * 100, hops)
                                : runPublicGas(web3j, chainId, deployer, contract, accounts, base + schemeOffset(scheme) + intermediaries * 100, hops);
                        BigInteger openGas = report.publicOpenGas.add(report.blindOpenGas);
                        BigInteger closeGas = report.publicCloseGas.add(report.blindCloseGas);
                        raw.add(new GasRow(scheme, intermediaries, hops, openGas.longValueExact(),
                                closeGas.longValueExact(), openGas.add(closeGas).longValueExact(), round));
                    }
                }
            }
        } finally {
            web3j.shutdown();
        }
        writeGasRaw(resultsDir.resolve("onchain_gas_by_intermediaries.csv"), raw);
        writeGasSummary(resultsDir.resolve("onchain_gas_by_intermediaries_summary.csv"), raw);
    }

    private static Runner runner(String scheme, int hops) throws Exception {
        switch (scheme) {
            case "AMHL":
                return () -> runAmhl(hops);
            case "LSBF":
                return () -> runLsbf(hops);
            case "Blitz":
                return () -> runBlitz(hops);
            case "UnlinkPCN":
                return () -> runShadowPay(hops);
            default:
                throw new IllegalArgumentException("unknown scheme: " + scheme);
        }
    }

    private static Object runAmhl(int hops) throws Exception {
        AmhlScheme.Setup setup = AmhlScheme.setup(hops);
        if (!AmhlScheme.verifySetup(setup)) {
            throw new IllegalStateException("AMHL setup verification failed");
        }
        List<BigInteger> openings = AmhlScheme.release(setup, setup.openings().get(hops - 1));
        for (int i = 0; i < hops; i++) {
            if (!AmhlScheme.verifyOpening(setup.locks().get(i), openings.get(i))) {
                throw new IllegalStateException("AMHL opening verification failed");
            }
        }
        return openings;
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

    private static Object runBlitz(int hops) throws Exception {
        BlitzSuccessPayment.Result result = BlitzSuccessPayment.pay(users(hops), blitzChannels(hops),
                BigInteger.TEN, BigInteger.valueOf(INTERMEDIARY_FEE), 100, 5);
        if (result.updatedChannels().size() != hops) {
            throw new IllegalStateException("Blitz channel count mismatch");
        }
        return result;
    }

    private static Object runShadowPay(int hops) throws Exception {
        ShadowPayPayment.Result result = ShadowPayPayment.pay(users(hops), shadowPayPublicChannels(hops),
                shadowPayPayerBlindChannel(hops), shadowPayPayeeBlindChannel(hops), 10, INTERMEDIARY_FEE);
        if (result.updatedPublicChannels().size() != Math.max(0, hops - 2)) {
            throw new IllegalStateException("UnlinkPCN public channel count mismatch");
        }
        verifyShadowPayAuthorizations(result, hops - 1);
        return result;
    }

    private static void verifyShadowPayAuthorizations(ShadowPayPayment.Result result, int intermediaryCount)
            throws Exception {
        VrsucScheme.AuthenticatedCommitment payerSideAuthorization =
                result.updatedPayerBlindChannel().rightState();
        VrsucScheme.AuthenticatedCommitment payeeSideAuthorization =
                result.updatedPayeeBlindChannel().leftState();
        for (int i = 0; i < intermediaryCount; i++) {
            ShadowPayPayment.BlindChannel channel = (i % 2 == 0)
                    ? result.updatedPayerBlindChannel()
                    : result.updatedPayeeBlindChannel();
            VrsucScheme.AuthenticatedCommitment authorization = (i % 2 == 0)
                    ? payerSideAuthorization
                    : payeeSideAuthorization;
            if (!VrsucScheme.vfAuth(authorization, channel.vrsucKeys().verificationKey())) {
                throw new IllegalStateException("UnlinkPCN authorization verification failed at intermediary " + i);
            }
        }
    }

    private static void warmup(Runner runner) throws Exception {
        for (int i = 0; i < WARMUP_PAYMENTS; i++) {
            blackhole = runner.run();
        }
    }

    private static long communicationBytes(String scheme, int hops) {
        switch (scheme) {
            case "AMHL":
                return amhlBytes(hops);
            case "LSBF":
                return lockSigBytes(hops);
            case "Blitz":
                return amhlBytes(hops) + lockSigBytes(hops);
            case "UnlinkPCN":
                return shadowPayBytes(Math.max(0, hops - 2));
            default:
                throw new IllegalArgumentException("unknown scheme: " + scheme);
        }
    }

    private static long amhlBytes(int channelCount) {
        long locks = (long) channelCount * G1_BYTES;
        long offsetCommitments = (long) (channelCount - 1) * G1_BYTES;
        long offsetProofs = (long) (channelCount - 1) * SCALAR_PROOF_BYTES;
        long releasedOpenings = (long) channelCount * SCALAR_BYTES;
        return locks + offsetCommitments + offsetProofs + releasedOpenings;
    }

    private static long lockSigBytes(int channelCount) {
        if (channelCount <= 0) {
            return 0;
        }
        long publicKeys = (long) channelCount * G1_BYTES;
        long publicKeyProofs = (long) channelCount * SCALAR_PROOF_BYTES;
        long locks = (long) (channelCount - 1) * LOCKSIG_LOCK_BYTES;
        long releasedSignatures = (long) channelCount * SCHNORR_SIGNATURE_BYTES;
        return publicKeys + publicKeyProofs + locks + releasedSignatures;
    }

    private static long shadowPayBytes(int plaintextIntermediaryChannels) {
        long transferCommitment = G1_BYTES;
        long transferOpeningProof = PEDERSEN_OPENING_PROOF_BYTES;
        long releaseChain = lockSigBytes(plaintextIntermediaryChannels);
        long blindStateUpdate = 4L * VRSUC_AUTHENTICATED_COMMITMENT_BYTES;
        return transferCommitment + transferOpeningProof + releaseChain + blindStateUpdate;
    }

    private static List<String> users(int hops) {
        ArrayList<String> out = new ArrayList<>(hops + 1);
        for (int i = 0; i <= hops; i++) {
            out.add("U" + i);
        }
        return out;
    }

    private static List<BlitzSuccessPayment.Channel> blitzChannels(int hops) {
        ArrayList<BlitzSuccessPayment.Channel> channels = new ArrayList<>(hops);
        for (int i = 0; i < hops; i++) {
            channels.add(new BlitzSuccessPayment.Channel("U" + i, "U" + (i + 1),
                    BigInteger.valueOf(1_000), BigInteger.valueOf(1_000)));
        }
        return channels;
    }

    private static List<ShadowPayPayment.PublicChannel> shadowPayPublicChannels(int hops) {
        int plaintextIntermediaryChannels = Math.max(0, hops - 2);
        ArrayList<ShadowPayPayment.PublicChannel> channels = new ArrayList<>(plaintextIntermediaryChannels);
        for (int i = 0; i < plaintextIntermediaryChannels; i++) {
            channels.add(new ShadowPayPayment.PublicChannel("U" + (i + 1), "U" + (i + 2),
                    BigInteger.valueOf(1_000), BigInteger.valueOf(1_000)));
        }
        return channels;
    }

    private static ShadowPayPayment.BlindChannel shadowPayPayerBlindChannel(int hops) throws Exception {
        return ShadowPayPayment.BlindChannel.open(
                "U0",
                "U1",
                BigInteger.valueOf(1_000),
                BigInteger.valueOf(1_000));
    }

    private static ShadowPayPayment.BlindChannel shadowPayPayeeBlindChannel(int hops) throws Exception {
        return ShadowPayPayment.BlindChannel.open(
                "U" + (hops - 1),
                "U" + hops,
                BigInteger.valueOf(1_000),
                BigInteger.valueOf(1_000));
    }

    private static GasReport runPublicGas(
            Web3j web3j,
            long chainId,
            Credentials deployer,
            String contract,
            List<Account> accounts,
            int channelIdBase,
            int publicChannels) throws Exception {
        GasReport report = new GasReport();
        for (int i = 0; i < publicChannels; i++) {
            Account left = accounts.get(i % accounts.size());
            Account right = accounts.get((i + 1) % accounts.size());
            BigInteger channelId = BigInteger.valueOf(channelIdBase + i);
            BigInteger leftBalance = BigInteger.valueOf(1_000);
            BigInteger rightBalance = BigInteger.valueOf(1_000);
            byte[] openDigest = digest(web3j, deployer.getAddress(), contract, publicOpenDigest(
                    channelId, left.address, right.address, leftBalance, rightBalance, BigInteger.ONE));
            TransactionReceipt openReceipt = sendFunction(web3j, chainId, deployer, contract, openPublicChannel(
                    channelId, left.address, right.address, leftBalance, rightBalance, BigInteger.ONE,
                    sign(openDigest, left.credentials), sign(openDigest, right.credentials)));
            report.publicOpenGas = report.publicOpenGas.add(openReceipt.getGasUsed());

            byte[] closeDigest = digest(web3j, deployer.getAddress(), contract, publicCloseDigest(
                    channelId, left.address, right.address, BigInteger.valueOf(990), BigInteger.valueOf(1_010), BigInteger.TWO));
            TransactionReceipt closeReceipt = sendFunction(web3j, chainId, deployer, contract, closePublicChannel(
                    channelId, BigInteger.valueOf(990), BigInteger.valueOf(1_010), BigInteger.TWO,
                    sign(closeDigest, left.credentials), sign(closeDigest, right.credentials)));
            report.publicCloseGas = report.publicCloseGas.add(closeReceipt.getGasUsed());
        }
        return report;
    }

    private static GasReport runShadowPayGas(
            Web3j web3j,
            long chainId,
            Credentials deployer,
            String contract,
            List<Account> accounts,
            int channelIdBase,
            int hops) throws Exception {
        GasReport report = runPublicGas(web3j, chainId, deployer, contract, accounts, channelIdBase,
                Math.max(0, hops - 2));
        addBlindChannelGas(web3j, chainId, deployer, contract, accounts, report,
                channelIdBase + 10_000, 0, 1, hops, 0);
        addBlindChannelGas(web3j, chainId, deployer, contract, accounts, report,
                channelIdBase + 10_001, hops - 1, hops, hops, 1);
        addAuthorizationVerificationGas(web3j, chainId, deployer, contract, report, channelIdBase, hops - 1);
        return report;
    }

    private static void addAuthorizationVerificationGas(
            Web3j web3j,
            long chainId,
            Credentials deployer,
            String contract,
            GasReport report,
            int channelIdBase,
            int intermediaryCount) throws Exception {
        for (int i = 0; i < intermediaryCount; i++) {
            TransactionReceipt receipt = sendFunction(web3j, chainId, deployer, contract,
                    verifyAuthorization(BigInteger.valueOf(channelIdBase + 20_000L + i)),
                    AUTHORIZATION_GAS_LIMIT);
            report.blindCloseGas = report.blindCloseGas.add(receipt.getGasUsed());
        }
    }

    private static void addBlindChannelGas(
            Web3j web3j,
            long chainId,
            Credentials deployer,
            String contract,
            List<Account> accounts,
            GasReport report,
            int channelIdValue,
            int leftIndex,
            int rightIndex,
            int hops,
            int offset) throws Exception {
        Account left = accounts.get(leftIndex % accounts.size());
        Account right = accounts.get(rightIndex % accounts.size());
        BigInteger channelId = BigInteger.valueOf(channelIdValue);
        CommitmentState openLeft = commitment(BigInteger.valueOf(1_000), BigInteger.valueOf(11 + hops + offset));
        CommitmentState openRight = commitment(BigInteger.valueOf(1_000), BigInteger.valueOf(17 + hops + offset));
        byte[] openDigest = digest(web3j, deployer.getAddress(), contract, blindOpenDigest(
                channelId, left.address, right.address, openLeft, openRight, BigInteger.ONE));
        TransactionReceipt openReceipt = sendFunction(web3j, chainId, deployer, contract, openBlindChannel(
                channelId, left.address, right.address, openLeft, openRight, BigInteger.ONE,
                sign(openDigest, left.credentials), sign(openDigest, right.credentials)));
        report.blindOpenGas = report.blindOpenGas.add(openReceipt.getGasUsed());

        CommitmentState closeLeft = commitment(BigInteger.valueOf(990), BigInteger.valueOf(23 + hops + offset));
        CommitmentState closeRight = commitment(BigInteger.valueOf(1_010), BigInteger.valueOf(31 + hops + offset));
        byte[] closeDigest = digest(web3j, deployer.getAddress(), contract, blindCloseDigest(
                channelId, left.address, right.address, closeLeft, closeRight, BigInteger.TWO));
        TransactionReceipt closeReceipt = sendFunction(web3j, chainId, deployer, contract, closeBlindChannel(
                channelId, closeLeft, closeRight, BigInteger.TWO,
                sign(closeDigest, left.credentials), sign(closeDigest, right.credentials)));
        report.blindCloseGas = report.blindCloseGas.add(closeReceipt.getGasUsed());
    }

    private static int schemeOffset(String scheme) {
        switch (scheme) {
            case "AMHL":
                return 1_000;
            case "LSBF":
                return 2_000;
            case "Blitz":
                return 3_000;
            case "UnlinkPCN":
                return 4_000;
            default:
                throw new IllegalArgumentException("unknown scheme: " + scheme);
        }
    }

    private static Function publicOpenDigest(BigInteger channelId, String left, String right,
                                             BigInteger leftBalance, BigInteger rightBalance, BigInteger nonce) {
        return function("publicOpenDigest", new Uint256(channelId), new Address(left), new Address(right),
                new Uint256(leftBalance), new Uint256(rightBalance), new Uint256(nonce));
    }

    private static Function publicCloseDigest(BigInteger channelId, String left, String right,
                                              BigInteger leftBalance, BigInteger rightBalance, BigInteger nonce) {
        return function("publicCloseDigest", new Uint256(channelId), new Address(left), new Address(right),
                new Uint256(leftBalance), new Uint256(rightBalance), new Uint256(nonce));
    }

    private static Function blindOpenDigest(BigInteger channelId, String left, String right,
                                            CommitmentState leftCommitment, CommitmentState rightCommitment,
                                            BigInteger nonce) {
        return function("blindOpenDigest", new Uint256(channelId), new Address(left), new Address(right),
                pointArray(leftCommitment), pointArray(rightCommitment), new Uint256(nonce));
    }

    private static Function blindCloseDigest(BigInteger channelId, String left, String right,
                                             CommitmentState leftCommitment, CommitmentState rightCommitment,
                                             BigInteger nonce) {
        return function("blindCloseDigest", new Uint256(channelId), new Address(left), new Address(right),
                pointArray(leftCommitment), pointArray(rightCommitment), new Uint256(nonce));
    }

    private static Function openPublicChannel(BigInteger channelId, String left, String right,
                                              BigInteger leftBalance, BigInteger rightBalance, BigInteger nonce,
                                              byte[] leftSignature, byte[] rightSignature) {
        return txFunction("openPublicChannel", new Uint256(channelId), new Address(left), new Address(right),
                new Uint256(leftBalance), new Uint256(rightBalance), new Uint256(nonce),
                new DynamicBytes(leftSignature), new DynamicBytes(rightSignature));
    }

    private static Function closePublicChannel(BigInteger channelId, BigInteger leftBalance, BigInteger rightBalance,
                                               BigInteger nonce, byte[] leftSignature, byte[] rightSignature) {
        return txFunction("closePublicChannel", new Uint256(channelId), new Uint256(leftBalance),
                new Uint256(rightBalance), new Uint256(nonce), new DynamicBytes(leftSignature),
                new DynamicBytes(rightSignature));
    }

    private static Function openBlindChannel(BigInteger channelId, String left, String right,
                                             CommitmentState leftCommitment, CommitmentState rightCommitment,
                                             BigInteger nonce, byte[] leftSignature, byte[] rightSignature) {
        return txFunction("openBlindChannel", new Uint256(channelId), new Address(left), new Address(right),
                pointArray(leftCommitment), pointArray(rightCommitment), new Uint256(nonce),
                new DynamicBytes(leftSignature), new DynamicBytes(rightSignature));
    }

    private static Function closeBlindChannel(BigInteger channelId, CommitmentState leftCommitment,
                                              CommitmentState rightCommitment, BigInteger nonce,
                                              byte[] leftSignature, byte[] rightSignature) {
        return txFunction("closeBlindChannel", new Uint256(channelId), openingArray(leftCommitment),
                openingArray(rightCommitment), new Uint256(nonce), new DynamicBytes(leftSignature),
                new DynamicBytes(rightSignature));
    }

    private static Function verifyAuthorization(BigInteger authorizationId) {
        return txFunction("verifyAuthorization", new Uint256(authorizationId));
    }

    private static StaticArray2<Uint256> pointArray(CommitmentState commitment) {
        return new StaticArray2<>(Uint256.class, new Uint256(commitment.x), new Uint256(commitment.y));
    }

    private static StaticArray4<Uint256> openingArray(CommitmentState commitment) {
        return new StaticArray4<>(Uint256.class, new Uint256(commitment.x), new Uint256(commitment.y),
                new Uint256(commitment.value), new Uint256(commitment.blinding));
    }

    private static Function function(String name, Type<?>... inputs) {
        return new Function(name, Arrays.asList(inputs), Collections.singletonList(new TypeReference<Bytes32>() {
        }));
    }

    private static Function txFunction(String name, Type<?>... inputs) {
        return new Function(name, Arrays.asList(inputs), Collections.emptyList());
    }

    private static byte[] digest(Web3j web3j, String from, String contract, Function function) throws Exception {
        EthCall call = web3j.ethCall(Transaction.createEthCallTransaction(from, contract, FunctionEncoder.encode(function)),
                DefaultBlockParameterName.LATEST).send();
        if (call.hasError()) {
            throw new IllegalStateException("eth_call failed: " + call.getError().getMessage());
        }
        List<Type> decoded = FunctionReturnDecoder.decode(call.getValue(), function.getOutputParameters());
        return ((Bytes32) decoded.get(0)).getValue();
    }

    private static TransactionReceipt sendFunction(Web3j web3j, long chainId, Credentials sender,
                                                   String contract, Function function) throws Exception {
        return sendRaw(web3j, chainId, sender, contract, FunctionEncoder.encode(function), CALL_GAS_LIMIT);
    }

    private static TransactionReceipt sendFunction(Web3j web3j, long chainId, Credentials sender,
                                                   String contract, Function function, BigInteger gasLimit)
            throws Exception {
        return sendRaw(web3j, chainId, sender, contract, FunctionEncoder.encode(function), gasLimit);
    }

    private static TransactionReceipt sendRaw(Web3j web3j, long chainId, Credentials sender, String to,
                                              String data, BigInteger gasLimit) throws Exception {
        BigInteger nonce = nonce(web3j, sender.getAddress());
        RawTransaction tx = to == null
                ? RawTransaction.createContractTransaction(nonce, GAS_PRICE, gasLimit, BigInteger.ZERO, data)
                : RawTransaction.createTransaction(nonce, GAS_PRICE, gasLimit, to, BigInteger.ZERO, data);
        byte[] signed = chainId <= 0
                ? TransactionEncoder.signMessage(tx, sender)
                : TransactionEncoder.signMessage(tx, chainId, sender);
        EthSendTransaction sent = web3j.ethSendRawTransaction(Numeric.toHexString(signed)).send();
        if (sent.hasError()) {
            throw new IllegalStateException("transaction failed: " + sent.getError().getMessage());
        }
        return waitForReceipt(web3j, sent.getTransactionHash());
    }

    private static TransactionReceipt waitForReceipt(Web3j web3j, String txHash) throws Exception {
        for (int i = 0; i < 120; i++) {
            EthGetTransactionReceipt response = web3j.ethGetTransactionReceipt(txHash).send();
            if (response.getTransactionReceipt().isPresent()) {
                TransactionReceipt receipt = response.getTransactionReceipt().get();
                if (!"0x1".equals(receipt.getStatus())) {
                    throw new IllegalStateException("transaction reverted: " + txHash + " status=" + receipt.getStatus());
                }
                return receipt;
            }
            Thread.sleep(500);
        }
        throw new IllegalStateException("timeout waiting for receipt: " + txHash);
    }

    private static BigInteger nonce(Web3j web3j, String address) throws IOException {
        return web3j.ethGetTransactionCount(address, DefaultBlockParameterName.PENDING).send().getTransactionCount();
    }

    private static long chainId(Web3j web3j) throws IOException {
        try {
            return web3j.ethChainId().send().getChainId().longValueExact();
        } catch (Exception ignored) {
            return Long.parseLong(web3j.netVersion().send().getNetVersion());
        }
    }

    private static byte[] sign(byte[] digest, Credentials credentials) {
        Sign.SignatureData signature = Sign.signPrefixedMessage(digest, credentials.getEcKeyPair());
        byte[] out = new byte[65];
        System.arraycopy(signature.getR(), 0, out, 0, 32);
        System.arraycopy(signature.getS(), 0, out, 32, 32);
        out[64] = signature.getV()[0];
        return out;
    }

    private static CommitmentState commitment(BigInteger value, BigInteger blinding) throws Exception {
        BigInteger scalar = Bn128.scalar(value.add(blinding.multiply(BigInteger.valueOf(2))));
        G1Point point = Bn128.generatorMul(scalar);
        return new CommitmentState(point.x.c0, point.y.c0, value, blinding);
    }

    private static List<Account> readAccounts(Path usersFile) throws IOException {
        List<String> lines = Files.readAllLines(usersFile, StandardCharsets.UTF_8);
        ArrayList<Account> accounts = new ArrayList<>();
        for (int i = 0; i < lines.size(); i++) {
            if ("ACCOUNT ADDRESS".equals(lines.get(i).trim())) {
                accounts.add(new Account(lines.get(i + 1).trim(), Credentials.create(lines.get(i + 3).trim())));
            }
        }
        return accounts;
    }

    private static double std(double[] values) {
        if (values.length < 2) {
            return 0.0;
        }
        double m = 0.0;
        for (double value : values) {
            m += value;
        }
        m /= values.length;
        double sum = 0.0;
        for (double value : values) {
            double d = value - m;
            sum += d * d;
        }
        return Math.sqrt(sum / (values.length - 1));
    }

    private static double stdLong(List<Long> values) {
        if (values.size() < 2) {
            return 0.0;
        }
        double m = 0.0;
        for (long value : values) {
            m += value;
        }
        m /= values.size();
        double sum = 0.0;
        for (long value : values) {
            double d = value - m;
            sum += d * d;
        }
        return Math.sqrt(sum / (values.size() - 1));
    }

    private static double stdDouble(List<Double> values) {
        if (values.size() < 2) {
            return 0.0;
        }
        double m = 0.0;
        for (double value : values) {
            m += value;
        }
        m /= values.size();
        double sum = 0.0;
        for (double value : values) {
            double d = value - m;
            sum += d * d;
        }
        return Math.sqrt(sum / (values.size() - 1));
    }

    private static void writeGasRaw(Path path, List<GasRow> rows) throws IOException {
        try (BufferedWriter out = Files.newBufferedWriter(path, StandardCharsets.UTF_8)) {
            out.write("scheme,intermediary_count,hop_count,open_gas,close_gas,total_gas,round\n");
            for (GasRow row : rows) {
                out.write(row.scheme + "," + row.intermediaries + "," + row.hops + "," + row.openGas + ","
                        + row.closeGas + "," + row.totalGas + "," + row.round + "\n");
            }
        }
    }

    private static void writeGasSummary(Path path, List<GasRow> rows) throws IOException {
        try (BufferedWriter out = Files.newBufferedWriter(path, StandardCharsets.UTF_8)) {
            out.write("scheme,intermediary_count,hop_count,mean_open_gas,std_open_gas,mean_close_gas,std_close_gas,mean_total_gas,std_total_gas\n");
            for (String scheme : SCHEMES) {
                for (int intermediaries = MIN_INTERMEDIARIES; intermediaries <= MAX_INTERMEDIARIES; intermediaries++) {
                    ArrayList<Long> open = new ArrayList<>();
                    ArrayList<Long> close = new ArrayList<>();
                    ArrayList<Long> total = new ArrayList<>();
                    for (GasRow row : rows) {
                        if (row.scheme.equals(scheme) && row.intermediaries == intermediaries) {
                            open.add(row.openGas);
                            close.add(row.closeGas);
                            total.add(row.totalGas);
                        }
                    }
                    out.write(String.format("%s,%d,%d,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f%n",
                            scheme, intermediaries, intermediaries + 1, meanLong(open), stdLong(open),
                            meanLong(close), stdLong(close), meanLong(total), stdLong(total)));
                }
            }
        }
    }

    private static void writeCommunicationRaw(Path path, List<CommunicationRow> rows) throws IOException {
        try (BufferedWriter out = Files.newBufferedWriter(path, StandardCharsets.UTF_8)) {
            out.write("scheme,intermediary_count,hop_count,payment_count,total_bytes,avg_bytes_per_payment,std_bytes_per_payment,round\n");
            for (CommunicationRow row : rows) {
                out.write(row.scheme + "," + row.intermediaries + "," + row.hops + "," + row.paymentCount + ","
                        + row.totalBytes + "," + row.avgBytes + "," + row.stdBytes + "," + row.round + "\n");
            }
        }
    }

    private static void writeCommunicationSummary(Path path, List<CommunicationRow> rows) throws IOException {
        try (BufferedWriter out = Files.newBufferedWriter(path, StandardCharsets.UTF_8)) {
            out.write("scheme,intermediary_count,hop_count,payment_count,mean_total_bytes,std_total_bytes,mean_avg_bytes_per_payment,std_avg_bytes_per_payment\n");
            for (String scheme : SCHEMES) {
                for (int intermediaries = MIN_INTERMEDIARIES; intermediaries <= MAX_INTERMEDIARIES; intermediaries++) {
                    ArrayList<Long> total = new ArrayList<>();
                    ArrayList<Double> avg = new ArrayList<>();
                    int paymentCount = PAYMENT_COUNT;
                    for (CommunicationRow row : rows) {
                        if (row.scheme.equals(scheme) && row.intermediaries == intermediaries) {
                            total.add(row.totalBytes);
                            avg.add(row.avgBytes);
                            paymentCount = row.paymentCount;
                        }
                    }
                    out.write(String.format("%s,%d,%d,%d,%.3f,%.3f,%.3f,%.3f%n",
                            scheme, intermediaries, intermediaries + 1, paymentCount,
                            meanLong(total), stdLong(total), meanDouble(avg), stdDouble(avg)));
                }
            }
        }
    }

    private static void writeComputationRaw(Path path, List<ComputationRow> rows) throws IOException {
        try (BufferedWriter out = Files.newBufferedWriter(path, StandardCharsets.UTF_8)) {
            out.write("scheme,intermediary_count,hop_count,payment_count,total_time_ms,avg_time_ms_per_payment,std_time_ms_per_payment,round\n");
            for (ComputationRow row : rows) {
                out.write(String.format("%s,%d,%d,%d,%.6f,%.9f,%.9f,%d%n",
                        row.scheme, row.intermediaries, row.hops, row.paymentCount,
                        row.totalMs, row.avgMs, row.stdMs, row.round));
            }
        }
    }

    private static void writeComputationSummary(Path path, List<ComputationRow> rows) throws IOException {
        try (BufferedWriter out = Files.newBufferedWriter(path, StandardCharsets.UTF_8)) {
            out.write("scheme,intermediary_count,hop_count,payment_count,mean_total_time_ms,std_total_time_ms,mean_avg_time_ms_per_payment,std_avg_time_ms_per_payment\n");
            for (String scheme : SCHEMES) {
                for (int intermediaries = MIN_INTERMEDIARIES; intermediaries <= MAX_INTERMEDIARIES; intermediaries++) {
                    ArrayList<Double> total = new ArrayList<>();
                    ArrayList<Double> avg = new ArrayList<>();
                    int paymentCount = PAYMENT_COUNT;
                    for (ComputationRow row : rows) {
                        if (row.scheme.equals(scheme) && row.intermediaries == intermediaries) {
                            total.add(row.totalMs);
                            avg.add(row.avgMs);
                            paymentCount = row.paymentCount;
                        }
                    }
                    out.write(String.format("%s,%d,%d,%d,%.6f,%.6f,%.9f,%.9f%n",
                            scheme, intermediaries, intermediaries + 1, paymentCount,
                            meanDouble(total), stdDouble(total), meanDouble(avg), stdDouble(avg)));
                }
            }
        }
    }

    private static double meanLong(List<Long> values) {
        double sum = 0.0;
        for (long value : values) {
            sum += value;
        }
        return values.isEmpty() ? 0.0 : sum / values.size();
    }

    private static double meanDouble(List<Double> values) {
        double sum = 0.0;
        for (double value : values) {
            sum += value;
        }
        return values.isEmpty() ? 0.0 : sum / values.size();
    }

    private interface Runner {
        Object run() throws Exception;
    }

    private static final class Account {
        private final String address;
        private final Credentials credentials;

        private Account(String address, Credentials credentials) {
            this.address = address;
            this.credentials = credentials;
        }
    }

    private static final class CommitmentState {
        private final BigInteger x;
        private final BigInteger y;
        private final BigInteger value;
        private final BigInteger blinding;

        private CommitmentState(BigInteger x, BigInteger y, BigInteger value, BigInteger blinding) {
            this.x = x;
            this.y = y;
            this.value = value;
            this.blinding = blinding;
        }
    }

    private static final class GasReport {
        private BigInteger publicOpenGas = BigInteger.ZERO;
        private BigInteger publicCloseGas = BigInteger.ZERO;
        private BigInteger blindOpenGas = BigInteger.ZERO;
        private BigInteger blindCloseGas = BigInteger.ZERO;
    }

    private static final class GasRow {
        private final String scheme;
        private final int intermediaries;
        private final int hops;
        private final long openGas;
        private final long closeGas;
        private final long totalGas;
        private final int round;

        private GasRow(String scheme, int intermediaries, int hops, long openGas, long closeGas, long totalGas, int round) {
            this.scheme = scheme;
            this.intermediaries = intermediaries;
            this.hops = hops;
            this.openGas = openGas;
            this.closeGas = closeGas;
            this.totalGas = totalGas;
            this.round = round;
        }
    }

    private static final class CommunicationRow {
        private final String scheme;
        private final int intermediaries;
        private final int hops;
        private final int paymentCount;
        private final long totalBytes;
        private final double avgBytes;
        private final double stdBytes;
        private final int round;

        private CommunicationRow(String scheme, int intermediaries, int hops, int paymentCount,
                                 long totalBytes, double avgBytes, double stdBytes, int round) {
            this.scheme = scheme;
            this.intermediaries = intermediaries;
            this.hops = hops;
            this.paymentCount = paymentCount;
            this.totalBytes = totalBytes;
            this.avgBytes = avgBytes;
            this.stdBytes = stdBytes;
            this.round = round;
        }
    }

    private static final class ComputationRow {
        private final String scheme;
        private final int intermediaries;
        private final int hops;
        private final int paymentCount;
        private final double totalMs;
        private final double avgMs;
        private final double stdMs;
        private final int round;

        private ComputationRow(String scheme, int intermediaries, int hops, int paymentCount,
                               double totalMs, double avgMs, double stdMs, int round) {
            this.scheme = scheme;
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
