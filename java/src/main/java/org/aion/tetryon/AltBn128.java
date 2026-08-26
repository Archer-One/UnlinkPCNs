package org.aion.tetryon;

import java.io.IOException;
import java.io.InputStream;
import java.math.BigInteger;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * Java wrapper for alt-bn128 curve implemented here: https://github.com/paritytech/bn
 * <p>
 * todo: the three functions have different failure mode. fix for production.
 * todo: move more of the point validation logic into the JNI wrapper. fix for production.
 */
public class AltBn128 {

    static {
        loadNativeLibrary();
    }

    private static void loadNativeLibrary() {
        try {
            System.loadLibrary("bn_jni");
            return;
        } catch (UnsatisfiedLinkError ignored) {
            // Fall back to the native library bundled in this Maven project.
        }

        String os = System.getProperty("os.name", "").toLowerCase();
        String resource;
        String suffix;
        if (os.contains("win")) {
            resource = "/native/windows-x86_64/bn_jni.dll";
            suffix = ".dll";
        } else if (os.contains("linux")) {
            resource = "/native/linux-x86_64/libbn_jni.so";
            suffix = ".so";
        } else {
            throw new UnsatisfiedLinkError("Unsupported platform for bundled bn_jni library: " + os);
        }

        try (InputStream in = AltBn128.class.getResourceAsStream(resource)) {
            if (in == null) {
                throw new UnsatisfiedLinkError("Missing bundled native library: " + resource);
            }
            Path extracted = Files.createTempFile("shadowpay-bn_jni-", suffix);
            extracted.toFile().deleteOnExit();
            Files.copy(in, extracted, java.nio.file.StandardCopyOption.REPLACE_EXISTING);
            System.load(extracted.toAbsolutePath().toString());
        } catch (IOException e) {
            UnsatisfiedLinkError error = new UnsatisfiedLinkError("Failed to extract bundled bn_jni library");
            error.initCause(e);
            throw error;
        }
    }

    private static final class Holder {
        protected static final AltBn128Jni INSTANCE = new AltBn128Jni();
    }

    // non-instantiable class
    private AltBn128() {
    }

    private static int WORD_SIZE = 32;
    // points in G1 are encoded like so: [p.x || p.y]. Each coordinate is 32-byte aligned.
    private static int G1_POINT_SIZE = 2 * WORD_SIZE;
    // points in G2, encoded like so: [p1[0].x || p1[0].y || p1[1].x || p2[1].y || p2[0].x]. Each coordinate is 32-byte aligned.
    private static int G2_POINT_SIZE = 4 * WORD_SIZE;

    // Runtime-facing implementation

    /**
     * Computes EC addition in G1
     * <p>
     * We do buffer size validation here (not done in JNI wrapper).
     * <p>
     * Failure Mode: Any illegal points yield a '0' as result.
     *
     * @param point1 point in G1, encoded like so: [p.x || p.y]. Each coordinate is 32-byte aligned.
     * @param point2 point in G1, encoded like so: [p.x || p.y]. Each coordinate is 32-byte aligned.
     */
    public static byte[] g1EcAdd(byte[] point1, byte[] point2) throws Exception {
        if (point1 == null || point2 == null ||
                point1.length != G1_POINT_SIZE || point2.length != G1_POINT_SIZE) {
            throw new IllegalArgumentException("G1 points must be 64-byte encodings");
        }

        // call jni
        return Holder.INSTANCE.g1EcAdd(point1, point2);
    }

    /**
     * Computes scalar multiplication in G1
     * <p>
     * We do buffer size validation here (not done in JNI wrapper).
     * <p>
     * Failure Mode: Any illegal points as input yields an Exception with message "NotOnCurve".
     *
     * @param point  point in G1, encoded like so: [p.x || p.y]. Each coordinate is 32-byte aligned.
     * @param scalar natural number (> 0), byte aligned to 32 bytes.
     */
    public static byte[] g1EcMul(byte[] point, BigInteger scalar) throws Exception {
        if (point == null || scalar == null || point.length != G1_POINT_SIZE || scalar.signum() < 0) {
            throw new IllegalArgumentException("G1 point must be 64 bytes and scalar must be non-negative");
        }

        // call jni
        return Holder.INSTANCE.g1EcMul(point, Util.serializeScalar(scalar));
    }

    /**
     * The Pairing itself is a transformation of the form G1 x G2 -> Gt, <br/>
     * where Gt is a subgroup of roots of unity in Fp12 field<br/>
     * <br/>
     * <p>
     * Pairing Check input is a sequence of point pairs, the result is either success (true) or failure (false) <br/>
     * <br/>
     * <p>
     * We do buffer size validation here (not done in JNI wrapper).
     * <p>
     * Failure Mode: Any illegal points as input yield a result 'false'.
     *
     * @param g1_point_list list of points in G1, encoded like so: [p1.x || p1.y || p2.x || p2.y || ...].
     *                      Each coordinate is byte aligned to 32 bytes.
     * @param g2_point_list list of points in G2, encoded like so: [p1[0].x || p1[0].y || p1[1].x || p2[1].y || p2[0].x || ...].
     *                      Each coordinate is byte aligned to 32 bytes.
     */
    public static boolean ecPair(byte[] g1_point_list, byte[] g2_point_list) throws Exception {
        if (g1_point_list == null || g2_point_list == null ||
                g1_point_list.length % G1_POINT_SIZE != 0 ||
                g2_point_list.length % G2_POINT_SIZE != 0) {
            throw new IllegalArgumentException("Pairing inputs are not well-aligned");
        }
        int g1_list_size = g1_point_list.length / G1_POINT_SIZE;
        int g2_list_size = g2_point_list.length / G2_POINT_SIZE;
        if (g1_list_size != g2_list_size) {
            throw new IllegalArgumentException("G1 and G2 pairing input counts differ");
        }

        // call jni
        return Holder.INSTANCE.ecPair(g1_point_list, g2_point_list);
    }

    // public static byte[] myPair(byte[] g1_point, byte[] g2_point) throws Exception {
    public static byte[] myPair(byte[] g1_point, byte[] g2_point) throws Exception {
        if (g1_point == null || g2_point == null ||
                g1_point.length != G1_POINT_SIZE || g2_point.length != G2_POINT_SIZE) {
            throw new IllegalArgumentException("Pairing points are not well-aligned");
        }
        byte[] result = Holder.INSTANCE.myPair(g1_point, g2_point);
        return result;
    }

    public static byte[] HashToG1(BigInteger num) throws Exception {
        if (num == null || num.signum() < 0) {
            throw new IllegalArgumentException("HashToG1 input must be non-negative");
        }
        return Holder.INSTANCE.HashToG1(Util.serializeScalar(num));
    }

    public static byte[] gtPow(byte[] gt_point, BigInteger exp) throws Exception {

        if (gt_point == null || gt_point.length != WORD_SIZE * 12 || exp == null || exp.signum() < 0) {
            throw new IllegalArgumentException("GT point must be 384 bytes and exponent must be non-negative");
        }

        // call jni
        byte[] result = Holder.INSTANCE.gtPow(gt_point, Util.serializeScalar(exp));
        return result;
    }

    public static int ping() {
        return Holder.INSTANCE.ping();
    }
}
