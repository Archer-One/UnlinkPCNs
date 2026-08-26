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

public final class OnChainGasBenchmark {
    private static final String GANACHE_URL = "http://127.0.0.1:7545";
    private static final BigInteger GAS_PRICE = BigInteger.valueOf(20_000_000_000L);
    private static final BigInteger DEPLOY_GAS_LIMIT = BigInteger.valueOf(6_000_000);
    private static final BigInteger CALL_GAS_LIMIT = BigInteger.valueOf(1_000_000);
    private static final int PUBLIC_CHANNELS = 9;
    private static final int BLIND_CHANNEL_ID = 10_000;

    private OnChainGasBenchmark() {
    }

    public static void main(String[] args) throws Exception {
        Path binPath = Paths.get(args.length > 0 ? args[0] : "build/contracts/ShadowPayChannels.bin");
        String bytecode = Files.readString(binPath, StandardCharsets.UTF_8).trim();
        if (!bytecode.startsWith("0x")) {
            bytecode = "0x" + bytecode;
        }

        List<Account> accounts = readAccounts(Paths.get("paper/users.txt"));
        if (accounts.size() < 10) {
            throw new IllegalStateException("Need at least 10 Ganache accounts in paper/users.txt");
        }

        Web3j web3j = Web3j.build(new HttpService(GANACHE_URL));
        try {
            long chainId = chainId(web3j);
            Credentials deployer = accounts.get(0).credentials;
            System.out.println("Ganache URL = " + GANACHE_URL);
            System.out.println("chainId = " + chainId);
            System.out.println("deployer = " + deployer.getAddress());

            TransactionReceipt deployReceipt = sendRaw(web3j, chainId, deployer, null, bytecode, DEPLOY_GAS_LIMIT);
            String contract = deployReceipt.getContractAddress();
            System.out.println("contract = " + contract);
            System.out.println("deploy gas = " + deployReceipt.getGasUsed());

            GasReport amhl = runPublicScheme(web3j, chainId, deployer, contract, accounts, 1_000);
            GasReport blitz = runPublicScheme(web3j, chainId, deployer, contract, accounts, 2_000);
            GasReport lockSig = runPublicScheme(web3j, chainId, deployer, contract, accounts, 3_000);
            GasReport shadowPay = runPublicScheme(web3j, chainId, deployer, contract, accounts, 4_000);

            Account blindLeft = accounts.get(8);
            Account blindRight = accounts.get(9);
            CommitmentState openLeft = commitment(BigInteger.valueOf(1_000), BigInteger.valueOf(11));
            CommitmentState openRight = commitment(BigInteger.valueOf(1_000), BigInteger.valueOf(17));
            BigInteger blindId = BigInteger.valueOf(BLIND_CHANNEL_ID);
            byte[] blindOpenDigest = digest(web3j, deployer.getAddress(), contract, blindOpenDigest(
                    blindId,
                    blindLeft.address,
                    blindRight.address,
                    openLeft,
                    openRight,
                    BigInteger.ONE));
            TransactionReceipt blindOpenReceipt = sendFunction(web3j, chainId, deployer, contract, openBlindChannel(
                    blindId,
                    blindLeft.address,
                    blindRight.address,
                    openLeft,
                    openRight,
                    BigInteger.ONE,
                    sign(blindOpenDigest, blindLeft.credentials),
                    sign(blindOpenDigest, blindRight.credentials)));
            shadowPay.blindOpenGas = blindOpenReceipt.getGasUsed();

            CommitmentState closeLeft = commitment(BigInteger.valueOf(990), BigInteger.valueOf(23));
            CommitmentState closeRight = commitment(BigInteger.valueOf(1_010), BigInteger.valueOf(31));
            byte[] blindCloseDigest = digest(web3j, deployer.getAddress(), contract, blindCloseDigest(
                    blindId,
                    blindLeft.address,
                    blindRight.address,
                    closeLeft,
                    closeRight,
                    BigInteger.TWO));
            TransactionReceipt blindCloseReceipt = sendFunction(web3j, chainId, deployer, contract, closeBlindChannel(
                    blindId,
                    closeLeft,
                    closeRight,
                    BigInteger.TWO,
                    sign(blindCloseDigest, blindLeft.credentials),
                    sign(blindCloseDigest, blindRight.credentials)));
            shadowPay.blindCloseGas = blindCloseReceipt.getGasUsed();

            printReport("AMHL", amhl, false);
            printReport("Blitz", blitz, false);
            printReport("LockSig", lockSig, false);
            printReport("ShadowPay", shadowPay, true);
        } finally {
            web3j.shutdown();
        }
    }

    private static GasReport runPublicScheme(
            Web3j web3j,
            long chainId,
            Credentials deployer,
            String contract,
            List<Account> accounts,
            int channelIdBase) throws Exception {
        GasReport report = new GasReport();
        for (int i = 0; i < PUBLIC_CHANNELS; i++) {
            Account left = accounts.get(i);
            Account right = accounts.get(i + 1);
            BigInteger channelId = BigInteger.valueOf(channelIdBase + i);
            BigInteger leftBalance = BigInteger.valueOf(1_000);
            BigInteger rightBalance = BigInteger.valueOf(1_000);

            byte[] openDigest = digest(web3j, deployer.getAddress(), contract, publicOpenDigest(
                    channelId,
                    left.address,
                    right.address,
                    leftBalance,
                    rightBalance,
                    BigInteger.ONE));
            TransactionReceipt openReceipt = sendFunction(web3j, chainId, deployer, contract, openPublicChannel(
                    channelId,
                    left.address,
                    right.address,
                    leftBalance,
                    rightBalance,
                    BigInteger.ONE,
                    sign(openDigest, left.credentials),
                    sign(openDigest, right.credentials)));
            report.publicOpenGas = report.publicOpenGas.add(openReceipt.getGasUsed());

            byte[] closeDigest = digest(web3j, deployer.getAddress(), contract, publicCloseDigest(
                    channelId,
                    left.address,
                    right.address,
                    BigInteger.valueOf(990),
                    BigInteger.valueOf(1_010),
                    BigInteger.TWO));
            TransactionReceipt closeReceipt = sendFunction(web3j, chainId, deployer, contract, closePublicChannel(
                    channelId,
                    BigInteger.valueOf(990),
                    BigInteger.valueOf(1_010),
                    BigInteger.TWO,
                    sign(closeDigest, left.credentials),
                    sign(closeDigest, right.credentials)));
            report.publicCloseGas = report.publicCloseGas.add(closeReceipt.getGasUsed());
        }
        return report;
    }

    private static void printReport(String scheme, GasReport report, boolean hasBlindChannel) {
        System.out.println();
        System.out.println("Success-case gas for 10-node " + scheme + " on-chain path");
        System.out.println("public channel count = " + PUBLIC_CHANNELS);
        System.out.println("blind channel count = " + (hasBlindChannel ? 1 : 0));
        System.out.println("public open total gas = " + report.publicOpenGas);
        System.out.println("public close total gas = " + report.publicCloseGas);
        System.out.println("public open avg gas = " + report.publicOpenGas.divide(BigInteger.valueOf(PUBLIC_CHANNELS)));
        System.out.println("public close avg gas = " + report.publicCloseGas.divide(BigInteger.valueOf(PUBLIC_CHANNELS)));
        if (hasBlindChannel) {
            System.out.println("blind open gas = " + report.blindOpenGas);
            System.out.println("blind close gas = " + report.blindCloseGas);
        }
        System.out.println("open total gas = " + report.publicOpenGas.add(report.blindOpenGas));
        System.out.println("close total gas = " + report.publicCloseGas.add(report.blindCloseGas));
        System.out.println("overall total gas = " + report.publicOpenGas
                .add(report.publicCloseGas)
                .add(report.blindOpenGas)
                .add(report.blindCloseGas));
    }

    private static Function publicOpenDigest(
            BigInteger channelId,
            String left,
            String right,
            BigInteger leftBalance,
            BigInteger rightBalance,
            BigInteger nonce) {
        return function("publicOpenDigest",
                new Uint256(channelId),
                new Address(left),
                new Address(right),
                new Uint256(leftBalance),
                new Uint256(rightBalance),
                new Uint256(nonce));
    }

    private static Function publicCloseDigest(
            BigInteger channelId,
            String left,
            String right,
            BigInteger leftBalance,
            BigInteger rightBalance,
            BigInteger nonce) {
        return function("publicCloseDigest",
                new Uint256(channelId),
                new Address(left),
                new Address(right),
                new Uint256(leftBalance),
                new Uint256(rightBalance),
                new Uint256(nonce));
    }

    private static Function blindOpenDigest(
            BigInteger channelId,
            String left,
            String right,
            CommitmentState leftCommitment,
            CommitmentState rightCommitment,
            BigInteger nonce) {
        return function("blindOpenDigest",
                new Uint256(channelId),
                new Address(left),
                new Address(right),
                pointArray(leftCommitment),
                pointArray(rightCommitment),
                new Uint256(nonce));
    }

    private static Function blindCloseDigest(
            BigInteger channelId,
            String left,
            String right,
            CommitmentState leftCommitment,
            CommitmentState rightCommitment,
            BigInteger nonce) {
        return function("blindCloseDigest",
                new Uint256(channelId),
                new Address(left),
                new Address(right),
                pointArray(leftCommitment),
                pointArray(rightCommitment),
                new Uint256(nonce));
    }

    private static Function openPublicChannel(
            BigInteger channelId,
            String left,
            String right,
            BigInteger leftBalance,
            BigInteger rightBalance,
            BigInteger nonce,
            byte[] leftSignature,
            byte[] rightSignature) {
        return txFunction("openPublicChannel",
                new Uint256(channelId),
                new Address(left),
                new Address(right),
                new Uint256(leftBalance),
                new Uint256(rightBalance),
                new Uint256(nonce),
                new DynamicBytes(leftSignature),
                new DynamicBytes(rightSignature));
    }

    private static Function closePublicChannel(
            BigInteger channelId,
            BigInteger leftBalance,
            BigInteger rightBalance,
            BigInteger nonce,
            byte[] leftSignature,
            byte[] rightSignature) {
        return txFunction("closePublicChannel",
                new Uint256(channelId),
                new Uint256(leftBalance),
                new Uint256(rightBalance),
                new Uint256(nonce),
                new DynamicBytes(leftSignature),
                new DynamicBytes(rightSignature));
    }

    private static Function openBlindChannel(
            BigInteger channelId,
            String left,
            String right,
            CommitmentState leftCommitment,
            CommitmentState rightCommitment,
            BigInteger nonce,
            byte[] leftSignature,
            byte[] rightSignature) {
        return txFunction("openBlindChannel",
                new Uint256(channelId),
                new Address(left),
                new Address(right),
                pointArray(leftCommitment),
                pointArray(rightCommitment),
                new Uint256(nonce),
                new DynamicBytes(leftSignature),
                new DynamicBytes(rightSignature));
    }

    private static Function closeBlindChannel(
            BigInteger channelId,
            CommitmentState leftCommitment,
            CommitmentState rightCommitment,
            BigInteger nonce,
            byte[] leftSignature,
            byte[] rightSignature) {
        return txFunction("closeBlindChannel",
                new Uint256(channelId),
                openingArray(leftCommitment),
                openingArray(rightCommitment),
                new Uint256(nonce),
                new DynamicBytes(leftSignature),
                new DynamicBytes(rightSignature));
    }

    private static StaticArray2<Uint256> pointArray(CommitmentState commitment) {
        return new StaticArray2<>(Uint256.class, new Uint256(commitment.x), new Uint256(commitment.y));
    }

    private static StaticArray4<Uint256> openingArray(CommitmentState commitment) {
        return new StaticArray4<>(
                Uint256.class,
                new Uint256(commitment.x),
                new Uint256(commitment.y),
                new Uint256(commitment.value),
                new Uint256(commitment.blinding));
    }

    private static Function function(String name, Type<?>... inputs) {
        return new Function(name, Arrays.asList(inputs), Collections.singletonList(new TypeReference<Bytes32>() {
        }));
    }

    private static Function txFunction(String name, Type<?>... inputs) {
        return new Function(name, Arrays.asList(inputs), Collections.emptyList());
    }

    private static byte[] digest(Web3j web3j, String from, String contract, Function function) throws Exception {
        String data = FunctionEncoder.encode(function);
        EthCall call = web3j.ethCall(
                Transaction.createEthCallTransaction(from, contract, data),
                DefaultBlockParameterName.LATEST).send();
        if (call.hasError()) {
            throw new IllegalStateException("eth_call failed: " + call.getError().getMessage());
        }
        List<Type> decoded = FunctionReturnDecoder.decode(call.getValue(), function.getOutputParameters());
        return ((Bytes32) decoded.get(0)).getValue();
    }

    private static TransactionReceipt sendFunction(
            Web3j web3j,
            long chainId,
            Credentials sender,
            String contract,
            Function function) throws Exception {
        return sendRaw(web3j, chainId, sender, contract, FunctionEncoder.encode(function), CALL_GAS_LIMIT);
    }

    private static TransactionReceipt sendRaw(
            Web3j web3j,
            long chainId,
            Credentials sender,
            String to,
            String data,
            BigInteger gasLimit) throws Exception {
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
        EthGetTransactionCount response = web3j.ethGetTransactionCount(address, DefaultBlockParameterName.PENDING).send();
        return response.getTransactionCount();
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
                String address = lines.get(i + 1).trim();
                String privateKey = lines.get(i + 3).trim();
                accounts.add(new Account(address, Credentials.create(privateKey)));
            }
        }
        return accounts;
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
}
