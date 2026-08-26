package org.aion.tetryon;

import java.math.BigInteger;
import java.nio.charset.Charset;
import java.util.Arrays;
import java.util.Random;

public class Util {

    public static final int FP_SIZE = 32;

    public static BigInteger getNegate(BigInteger x) {
        return x.negate().mod(new BigInteger("21888242871839275222246405745257275088548364400416034343698204186575808495617"));
    }

    //此方法返回一个模数范围内的256位的随机值
    public static BigInteger getRandom() {
        final BigInteger FIELD_MODULUS = new BigInteger("21888242871839275222246405745257275088548364400416034343698204186575808495617");

        Random random = new Random();
        int len = FIELD_MODULUS.bitLength();
        BigInteger randNum = new BigInteger(len, random).mod(FIELD_MODULUS);
        return randNum;
    }

    //此方法返回一个256位的随机值
    public static BigInteger getRandom_2() {
        final BigInteger FIELD_MODULUS = new BigInteger("21888242871839275222246405745257275088548364400416034343698204186575808495617");

        Random random = new Random();
        int len = FIELD_MODULUS.bitLength();
        BigInteger randNum = new BigInteger(len, random);
        return randNum;
    }

    public static byte[] serializeG1(G1Point p) {
        byte[] data = new byte[FP_SIZE * 2];

        byte[] px = toFixedBytes(p.x.c0, FP_SIZE);
        System.arraycopy(px, 0, data, 0, FP_SIZE);

        byte[] py = toFixedBytes(p.y.c0, FP_SIZE);
        System.arraycopy(py, 0, data, FP_SIZE, FP_SIZE);

        return data;
    }

    public static G1Point deserializeG1(byte[] data) {
        byte[] pxData = Arrays.copyOfRange(data, 0, FP_SIZE);
        byte[] pyData = Arrays.copyOfRange(data, FP_SIZE, data.length);

        Fp p1x = new Fp(new BigInteger(1, pxData));
        Fp p1y = new Fp(new BigInteger(1, pyData));

        G1Point p1 = new G1Point(p1x, p1y);
        return p1;
    }

    public static GtPoint deserializeGt(byte[] data) {
        Fp[] ci = new Fp[12];
        for (int i = 0; i < 12; i++) {
            byte[] cData = Arrays.copyOfRange(data, FP_SIZE * i, FP_SIZE * (i + 1));
            Fp c = new Fp(new BigInteger(1, cData));
            ci[i] = c;
        }

        GtPoint reuslt = new GtPoint(ci);
        return reuslt;
    }

    public static byte[] serializeGt(GtPoint p) {
        byte[] data = new byte[FP_SIZE * 12]; // zero byte array
        for (int i = 0; i < 12; i++) {
            byte[] c_byte = toFixedBytes(p.ci[i].c0, FP_SIZE);
            System.arraycopy(c_byte, 0, data, FP_SIZE * i, FP_SIZE);

        }
        return data;
    }

    public static byte[] serializeG2(G2Point p) {
        byte[] data = new byte[FP_SIZE * 4]; // zero byte array

        byte[] px1 = toFixedBytes(p.x.a, FP_SIZE);
        System.arraycopy(px1, 0, data, 0, FP_SIZE);

        byte[] px2 = toFixedBytes(p.x.b, FP_SIZE);
        System.arraycopy(px2, 0, data, FP_SIZE, FP_SIZE);

        byte[] py1 = toFixedBytes(p.y.a, FP_SIZE);
        System.arraycopy(py1, 0, data, FP_SIZE * 2, FP_SIZE);

        byte[] py2 = toFixedBytes(p.y.b, FP_SIZE);
        System.arraycopy(py2, 0, data, FP_SIZE * 3, FP_SIZE);
        return data;
    }

    public static G2Point deserializeG2(byte[] data) {
        byte[] px1Data = Arrays.copyOfRange(data, 0, FP_SIZE * 1);
        byte[] px2Data = Arrays.copyOfRange(data, FP_SIZE * 1, FP_SIZE * 2);
        byte[] py1Data = Arrays.copyOfRange(data, FP_SIZE * 2, FP_SIZE * 3);
        byte[] py2Data = Arrays.copyOfRange(data, FP_SIZE * 3, FP_SIZE * 4);

        Fp2 px = new Fp2(new BigInteger(1, px1Data), new BigInteger(1, px2Data));
        Fp2 py = new Fp2(new BigInteger(1, py1Data), new BigInteger(1, py2Data));

        G2Point point = new G2Point(px, py);
        return point;
    }


    public static byte[] serializeScalar(BigInteger scalar) {
        if (scalar == null || scalar.signum() < 0) {
            throw new IllegalArgumentException("Scalar must be non-negative");
        }
        return toFixedBytes(scalar, FP_SIZE);

    }

    private static final char[] HEX_ARRAY = "0123456789abcdef".toCharArray();

    public static String bytesToHex(byte[] bytes) {
        char[] hexChars = new char[bytes.length * 2];

        for (int j = 0; j < bytes.length; j++) {
            int v = bytes[j] & 0xFF;
            hexChars[j * 2] = HEX_ARRAY[v >>> 4];
            hexChars[j * 2 + 1] = HEX_ARRAY[v & 0x0F];
        }

        return new String(hexChars);
    }

    public static BigInteger inverse(BigInteger e) {

        BigInteger filed = new BigInteger("21888242871839275222246405745257275088548364400416034343698204186575808495617");
        BigInteger eInverse = e.modInverse(filed);


        return eInverse;

    }

    public static GtPoint stringToGtPoint(String gtPointStr){
        byte[] gtPointByte = gtPointStr.getBytes(Charset.forName("ISO-8859-1"));
        return Util.deserializeGt(gtPointByte);

    }

    public static G1Point stringToG1Point(String g1PointStr){
        byte[] g1PointByte = g1PointStr.getBytes(Charset.forName("ISO-8859-1"));
        return Util.deserializeG1(g1PointByte);
    }

    public static String g1PointToString(G1Point g1Point){

        byte[] g1PointByte = Util.serializeG1(g1Point);
        return new String(g1PointByte, Charset.forName("ISO-8859-1"));
    }

    public static String gtPointToString(GtPoint gtPoint){

        byte[] gtPointByte = Util.serializeGt(gtPoint);
        return new String(gtPointByte, Charset.forName("ISO-8859-1"));
    }

    private static byte[] toFixedBytes(BigInteger value, int size) {
        if (value == null || value.signum() < 0) {
            throw new IllegalArgumentException("Value must be non-negative");
        }

        byte[] raw = value.toByteArray();
        int start = raw.length > 1 && raw[0] == 0 ? 1 : 0;
        int length = raw.length - start;
        if (length > size) {
            throw new IllegalArgumentException("Value does not fit in " + size + " bytes");
        }

        byte[] out = new byte[size];
        System.arraycopy(raw, start, out, size - length, length);
        return out;
    }
}
