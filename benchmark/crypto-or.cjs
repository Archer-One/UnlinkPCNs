"use strict";
// Reference implementation for timing. Numbers use fixed-width big-endian encodings.
const native = require("./native.node");
const { bn254: bn } = require("@noble/curves/bn254");
const { randomBytes, createHash } = require("node:crypto");
const {
  SigningKey,
  computeAddress,
  recoverAddress,
  keccak256,
  getBytes,
} = require("ethers");
const assert = require("node:assert/strict");
const { Fr, Fp, Fp12 } = bn.fields,
  P = bn.G1.Point,
  Q = bn.G2.Point,
  B = P.BASE,
  G = Q.BASE,
  q = Fr.ORDER;
const mod = (x) => ((x % q) + q) % q;
const bytes = (x, n = 32) => {
  assert(x >= 0n && x < 1n << BigInt(8 * n));
  return Buffer.from(x.toString(16).padStart(2 * n, "0"), "hex");
};
const num = (b) => BigInt("0x" + b.toString("hex"));
const digest = (b) => createHash("sha256").update(b).digest();
const rand = () => {
  for (;;) {
    const n = num(randomBytes(32));
    if (n > 0n && n < q) return n;
  }
};
function nativeMultiply(p,x) {
  if (x===0n || p.is0()) return p.constructor.ZERO;
  const b=native.bnMul(enc(p),bytes(x));
  if(b.every(x=>x===0))return p.constructor.ZERO;
  if(b.length===64)return P.fromAffine({x:num(b.subarray(0,32)),y:num(b.subarray(32,64))});
  return Q.fromAffine({x:{c0:num(b.subarray(0,32)),c1:num(b.subarray(32,64))},y:{c0:num(b.subarray(64,96)),c1:num(b.subarray(96,128))}});
}
const mul = (p,x) => nativeMultiply(p,mod(x));
function pack(...parts) {
  return Buffer.concat(
    parts.map((b) => Buffer.concat([bytes(BigInt(b.length), 4), b])),
  );
}
function unpack(buf) {
  const out = [];
  for (let i = 0; i < buf.length; ) {
    assert(i + 4 <= buf.length);
    const n = buf.readUInt32BE(i);
    i += 4;
    assert(i + n <= buf.length);
    out.push(buf.subarray(i, i + n));
    i += n;
  }
  return out;
}
const named = (tag, ...parts) =>
  pack(Buffer.from("UnlinkPCN/benchmark/v1/" + tag), ...parts);
function basis(label) {
  for (let i = 0; ; i++) {
    const x = num(digest(named(label, bytes(BigInt(i)))));
    if (x >= Fp.ORDER) continue;
    const a = Fp.add(Fp.mul(Fp.sqr(x), x), 3n);
    try {
      let y = Fp.sqrt(a);
      if (y % 2n) y = Fp.neg(y);
      return P.fromAffine({ x, y });
    } catch {}
  }
}
const R = basis("blind"),
  D = basis("channel"),
  V = basis("version");
function enc(p) {
  const { x, y } = p.toAffine();
  return typeof x === "bigint"
    ? Buffer.concat([bytes(x), bytes(y)])
    : Buffer.concat([bytes(x.c0), bytes(x.c1), bytes(y.c0), bytes(y.c1)]);
}
function dec(b) {
  assert(b.length === 64 || b.length === 128);
  const a = [];
  for (let i = 0; i < b.length; i += 32) {
    let x = num(b.subarray(i, i + 32));
    assert(x < Fp.ORDER);
    a.push(x);
  }
  const p =
    a.length === 2
      ? P.fromAffine({ x: a[0], y: a[1] })
      : Q.fromAffine({ x: { c0: a[0], c1: a[1] }, y: { c0: a[2], c1: a[3] } });
  p.assertValidity();
  return p;
}
const stateWire = (a) => pack(...a.map(enc));
function stateRead(w) {
  const l = unpack(w);
  assert.deepEqual(
    l.map((b) => b.length),
    [64, 64, 64, 128, 64],
  );
  return l.map(dec);
}
const commit = (v, d, ver, r) =>
  mul(B, v).add(mul(D, d)).add(mul(V, ver)).add(mul(R, r));
function signState(C, y) {
  const s = rand(),
    inv = Fr.inv(s);
  return [C, mul(B.add(mul(C, y)), inv), mul(B, s), mul(G, s), mul(R, y * inv)];
}
function verifyState(a, Y) {
  const [C, Z, S, H, T] = a;
  assert(!S.is0() && !H.is0());
  const one = (pairs) => {
    const p = pairs
      .filter(([g, h]) => !g.is0() && !h.is0())
      .map(([g1, g2]) => ({ g1, g2 }));
    return !p.length || native.bnPairingCheck(Buffer.concat(p.map(({g1,g2})=>Buffer.concat([enc(g1),enc(g2)]))));
  };
  assert(
    one([
      [Z, H],
      [B.negate(), G],
      [C.negate(), Y],
    ]),
    "authentication",
  );
  assert(
    one([
      [B, H],
      [S.negate(), G],
    ]),
    "same scalar",
  );
  assert(
    one([
      [T, H],
      [R.negate(), Y],
    ]),
    "blinding key",
  );
}
function refresh(a) {
  const [C, Z, S, H, T] = a,
    d = rand(),
    s = rand(),
    inv = Fr.inv(s);
  return {
    delta: d,
    state: [
      C.add(mul(R, d)),
      mul(Z.add(mul(T, d)), inv),
      mul(S, s),
      mul(H, s),
      mul(T, inv),
    ],
  };
}
const change = (C, x, k) => C.add(mul(B, x)).add(mul(V, k));
function verifyUpdate(old, next, x, k, Y) {
  verifyState(old, Y);
  assert(change(old[0], x, k).equals(next[0]), "incorrect delta");
  verifyState(next, Y);
}
function party() {
  const key = new SigningKey(bytes(rand()));
  return {
    key,
    id: Buffer.from(computeAddress(key.publicKey).slice(2), "hex"),
  };
}
function sign(p, tag, m) {
  return Buffer.from(getBytes(p.key.sign(keccak256(named(tag, m))).serialized));
}
function verify(id, tag, m, s) {
  assert.equal(
    recoverAddress(keccak256(named(tag, m)), "0x" + s.toString("hex"))
      .toLowerCase()
      .slice(2),
    id.toString("hex"),
  );
}
const scalar = (b) => {
  assert.equal(b.length, 32);
  const x = num(b);
  assert(x < q);
  return x;
};
const challenge = (scope, i, E, t0, t1) =>
  mod(
    num(
      digest(
        named("bit-or", scope, bytes(BigInt(i)), enc(E), enc(t0), enc(t1)),
      ),
    ),
  );
function proveSide(value, opening, width, scope) {
  assert(value >= 0n && value < 1n << BigInt(width));
  let remaining = mod(opening);
  const records = [];
  for (let i = 0; i < width; i++) {
    const w = 1n << BigInt(i),
      bit = Number((value / w) % 2n);
    const r = i === width - 1 ? mod(remaining * Fr.inv(w)) : rand();
    remaining = mod(remaining - w * r);
    const E = mul(R, r).add(mul(B, BigInt(bit))),
      h = [E, E.subtract(B)],
      c = [0n, 0n],
      z = [0n, 0n],
      t = [null, null];
    const real = rand(),
      fake = 1 - bit;
    c[fake] = rand();
    z[fake] = rand();
    t[bit] = mul(R, real);
    t[fake] = mul(R, z[fake]).subtract(mul(h[fake], c[fake]));
    c[bit] = mod(challenge(scope, i, E, ...t) - c[fake]);
    z[bit] = mod(real + c[bit] * r);
    records.push(
      Buffer.concat([
        enc(E),
        ...c.map((n) => bytes(n)),
        ...z.map((n) => bytes(n)),
      ]),
    );
  }
  return Buffer.concat(records);
}
function verifySide(target, proof, width, scope) {
  assert.equal(proof.length, width * 192);
  let total = P.ZERO;
  for (let i = 0; i < width; i++) {
    const row = proof.subarray(i * 192, (i + 1) * 192),
      E = dec(row.subarray(0, 64));
    const c = [scalar(row.subarray(64, 96)), scalar(row.subarray(96, 128))],
      z = [scalar(row.subarray(128, 160)), scalar(row.subarray(160, 192))];
    const ts = [E, E.subtract(B)].map((h, j) =>
      mul(R, z[j]).subtract(mul(h, c[j])),
    );
    assert.equal(mod(c[0] + c[1]), challenge(scope, i, E, ...ts));
    total = total.add(mul(E, 1n << BigInt(i)));
  }
  assert(total.equals(target), "range commitment");
}
function rangeInputs(C, d, ver, x, cap, ctx) {
  assert(x > 0n && x <= cap && cap < 1n << 64n);
  const width = cap.toString(2).length;
  const A = C.subtract(mul(D, d)).subtract(mul(V, ver));
  const tag = digest(
    named("range", ctx, enc(C), bytes(d), bytes(ver), bytes(x), bytes(cap)),
  );
  return {
    width,
    targets: [A.subtract(mul(B, x)), mul(B, cap).subtract(A)],
    scopes: [named("lower", tag), named("upper", tag)],
  };
}
function proveRange(h, C, x, ctx) {
  const { width, scopes } = rangeInputs(C, h.d, h.ver, x, h.cap, ctx);
  return pack(
    proveSide(h.v - x, h.r, width, scopes[0]),
    proveSide(h.cap - h.v, -h.r, width, scopes[1]),
  );
}
function verifyRange(C, d, v, x, cap, ctx, proof) {
  const { width, targets, scopes } = rangeInputs(C, d, v, x, cap, ctx),
    parts = unpack(proof);
  assert.equal(parts.length, 2);
  for (let j = 0; j < 2; j++)
    verifySide(targets[j], parts[j], width, scopes[j]);
}
module.exports = {
  assert,
  bn,
  mod,
  rand,
  bytes,
  num,
  pack,
  unpack,
  named,
  digest,
  enc,
  dec,
  stateWire,
  stateRead,
  commit,
  signState,
  verifyState,
  verifyUpdate,
  refresh,
  change,
  party,
  sign,
  verify,
  proveRange,
  verifyRange,
  mul,
  G,
  R,
  B,
  D,
  V,
  q,
};
