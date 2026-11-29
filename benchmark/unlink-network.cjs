"use strict";
const c = require("./crypto.cjs");
const { performance } = require("node:perf_hooks");
const { setTimeout: pause } = require("node:timers/promises");
const { randomBytes } = require("node:crypto");
const {
  assert,
  bytes,
  num,
  pack,
  unpack,
  named,
  digest,
  stateWire,
  stateRead,
  rand,
  mod,
  mul,
  G,
  commit,
  signState,
  verifyState,
  verifyUpdate,
  refresh,
  change,
  sign,
  verify,
  party,
} = c;
const { T, admit, releaseTick } = require("./schedule.cjs");
const u = (n) => bytes(BigInt(n), 8);
const domain = (cid) => mod(num(digest(named("domain", cid))));
function userState(value, capacity, y, version = 1n) {
  const cid = randomBytes(32),
    d = domain(cid),
    r = rand(),
    v = BigInt(value),
    cap = BigInt(capacity);
  return {
    cid,
    d,
    r,
    v,
    cap,
    ver: version,
    state: signState(commit(v, d, version, r), y),
  };
}
function fixture(k, width = 8) {
  assert(k >= 1 && k <= 12);
  const cap = (1n << BigInt(width)) - 1n;
  assert(cap >= 31n);
  const users = Array.from({ length: k + 3 }, party),
    ys = Array.from({ length: k }, rand);
  return {
    k,
    width,
    users,
    ys,
    pub: ys.map((y) => mul(G, y)),
    payer: userState(cap / 2n, cap, ys[0]),
    candidates: [
      userState(cap / 3n, cap, ys[k - 1]),
      userState(cap / 4n, cap, ys[k - 1]),
    ],
    edges: Array.from({ length: k - 1 }, () => ({
      left: cap / 2n,
      right: cap - cap / 2n,
      id: randomBytes(32),
    })),
    h: 1n,
  };
}
class Wire {
  constructor(scheduled, batchClock, transport, k) {
    this.transport=transport; this.k=k; this.counts={}; this.network_ms=0;
    this.scheduled = scheduled;
    this.batchClock = batchClock;
    this.start = performance.now() + (batchClock
      ? Number(batchClock.startNs - process.hrtime.bigint()) / 1e6 : 0);
    this.wait = 0;
    this.bytes = 0;
    this.frames = 0;
    this.jitter = 0;
    this.phases = {};
  }
  async at(phase, tick) {
    if (this.batchClock && phase === "setup" && tick === 0) {
      const actualOffsetMs = await this.batchClock.dispatch;
      assert(actualOffsetMs <= T.tickTolerance, "Setup dispatch jitter bound");
      this.jitter = Math.max(this.jitter, actualOffsetMs);
      return;
    }
    if (this.scheduled) {
      const arrival = performance.now() - this.start;
      if (arrival > tick + 1 && tick !== 0)
        throw Error(
          "missed readiness cutoff " +
            phase +
            " " +
            tick +
            " at " +
            arrival.toFixed(2),
        );
      const s = performance.now();
      while (performance.now() - this.start < tick) {
        await pause(
          Math.max(1, Math.floor(tick - (performance.now() - this.start))),
        );
      }
      this.wait += performance.now() - s;
      this.jitter = Math.max(
        this.jitter,
        performance.now() - this.start - tick,
      );
    }
    if (this.scheduled)
      assert(this.jitter <= T.tickTolerance, "dispatch jitter bound");
  }
  async send(phase, tick, body) {
    await this.at(phase, tick);
    const packet = pack(Buffer.from(phase), body);
    this.bytes += packet.length;
    this.frames++;
    this.phases[phase] = (this.phases[phase] || 0) + packet.length;
    const ix=this.counts[phase]||0;this.counts[phase]=ix+1;
    let src,dst,anon=false;
    if(phase==='setup'){src=ix===0?0:this.k+1;dst=ix===0?this.k+1:0;anon=true;}
    else if(phase==='cash'){src=0;dst=this.k+1;anon=true;}
    else if(phase==='lock'){
      if(ix<4){src=ix%2;dst=1-src;}
      else {const edge=1+Math.floor((ix-4)/2);src=ix%2===0?edge:edge+1;dst=ix%2===0?edge+1:edge;}
    } else if(phase==='release'){
      if(ix<this.k){src=this.k-ix;dst=src-1;}else{src=0;dst=1;}
    }else throw Error('unknown phase '+phase);
    const nt=performance.now();
    const received=this.transport?await this.transport.send(src,dst,anon,packet):Buffer.from(packet);
    this.network_ms+=performance.now()-nt;
    const [label, payload] = unpack(received);
    assert.equal(label.toString(), phase);
    return payload;
  }
}
function suffix(route, first, m, sigs) {
  assert.equal(sigs.length, route.length - first);
  for (let i = first; i < route.length; i++)
    verify(route[i].id, "release", m, sigs[i - first]);
}
async function payment(
  f,
  {
    scheduled = false,
    recipient = 0,
    amount = 3n,
    epochIndex = 1,
    expireLock = false,
    exercise = null,
    timetable = T,
    publicChannel = null,
    batchClock = null,
    deferBusy = false,
    transport = null,
    onFinalized = null,
    sessionId = null,
    lifecycleCheck = null,
  } = {},
) {
  const { k, users, ys, pub, payer, candidates, edges } = f,
    r = users.slice(0, k + 1),
    payee = candidates[recipient],
    x = amount;
  assert(
    !f.pending &&
      (deferBusy || !payee.pending) &&
      payer.v >= x &&
      payee.v + x <= payee.cap &&
      x > 0n,
  );
  const payerBefore = payer.v,
    payeeBefore = payee.v,
    other = candidates[1 - recipient].v;
  const cuts = admit(k, timetable);
  const wire = new Wire(scheduled, batchClock, transport, k);
  const sid = sessionId === null ? randomBytes(32) : Buffer.from(sessionId),
    pid = randomBytes(32),
    epoch = u(epochIndex);
  assert.equal(sid.length, 32, "session label length");
  const terms = pack(epoch, sid, u(x), u(cuts[0]), u(timetable.prep));
  const [ep, sess, amt, relCut, prepCut] = unpack(
    await wire.send("setup", timetable.setup, terms),
  );
  assert(
    ep.equals(epoch) &&
      sess.equals(sid) &&
      num(amt) === x &&
      num(relCut) === BigInt(cuts[0]) &&
      num(prepCut) === BigInt(timetable.prep),
  );
  // The receiving wallet handles delivered Setup requests in local order.
  // A busy wallet sends no preparation. Test instrumentation stays local.
  if (payee.pending && deferBusy) return { deferred: true };
  if (lifecycleCheck) await lifecycleCheck("prepare");
  assert(!payee.pending, "receiving channel already has a preparation");
  const dest = refresh(payee.state);
  payee.pending = { sid, oldVersion: payee.ver, oldValue: payee.v };
  const oldDest = await wire.send("setup", timetable.reply, stateWire(dest.state));
  verifyState(stateRead(oldDest), pub[k - 1]);
  const deadlines = pack(...cuts.map(u));
  const ctx = pack(
    epoch,
    sid,
    pid,
    pack(...r.map((p) => p.id)),
    u(x),
    deadlines,
    oldDest,
  );
  const from = refresh(payer.state),
    payerWire = stateWire(from.state),
    opening = mod(payer.r + from.delta);
  if (lifecycleCheck) await lifecycleCheck("authorize-lock");
  const proof = c.proveRange({ ...payer, r: opening }, from.state[0], x, ctx);
  const [ctx1, src, reqVer, rp] = unpack(
    await wire.send("lock", timetable.lock, pack(ctx, payerWire, u(payer.ver), proof)),
  );
  assert(ctx1.equals(ctx) && num(reqVer) === payer.ver && !f.pending);
  const pred = stateRead(src);
  verifyState(pred, pub[0]);
  c.verifyRange(pred[0], domain(payer.cid), payer.ver, x, payer.cap, ctx1, rp);
  const a = ++f.h,
    delta = a - payer.ver;
  assert(delta > 0n);
  const debit = signState(change(pred[0], -x, delta), ys[0]);
  f.pending = { a, ctx: digest(ctx), debit: stateWire(debit) };
  const [attempt, proposal] = unpack(
    await wire.send("lock", timetable.candidate, pack(u(a), f.pending.debit)),
  );
  assert.equal(num(attempt), a);
  const acceptedDebit = stateRead(proposal);
  verifyUpdate(from.state, acceptedDebit, -x, delta, pub[0]);
  const lock = pack(
    payer.cid,
    u(payer.ver),
    attempt,
    u(x),
    ctx,
    src,
    proposal,
    relCut,
  );
  const initSig = await wire.send(
    "lock",
    timetable.payerLock,
    sign(users[0], "payer-lock", lock),
  );
  verify(r[0].id, "payer-lock", lock, initSig);
  const ack = await wire.send(
    "lock",
    timetable.lockAck,
    sign(r[1], "payer-lock", lock),
  );
  verify(r[1].id, "payer-lock", lock, ack);
  const signedLock = { lock, payerSignature: initSig, relaySignature: ack };
  if (expireLock) {
    // The test driver advances its ledger past the cutoff without any release.
    f.pending = null;
    delete payee.pending;
    return {
      signedLock,
      candidate: acceptedDebit,
      opening,
      version: a,
      balance: payer.v - x,
    };
  }
  for (let i = 1; i < k; i++) {
    const edge = edges[i - 1];
    assert(edge.left >= x && !edge.pending);
    const obligation = pack(edge.id, ctx, r[i].id, r[i + 1].id, u(x), u(i + 1));
    const [terms, s] = unpack(
      await wire.send(
        "lock",
        timetable.link + (i - 1) * 210,
        pack(obligation, sign(r[i], "edge-lock", obligation)),
      ),
    );
    assert(terms.equals(obligation));
    verify(r[i].id, "edge-lock", terms, s);
    edge.pending = digest(terms);
    const t = await wire.send(
      "lock",
      timetable.link + (i - 1) * 210 + 90,
      sign(r[i + 1], "edge-lock", terms),
    );
    verify(r[i + 1].id, "edge-lock", terms, t);
    if (publicChannel) await publicChannel.reserve(i, terms, s, t);
  }
  await wire.at("terminal work", releaseTick(k, timetable) - timetable.terminalWork);
  const termStart = performance.now();
  assert(k === 1 ? f.pending : edges[k - 2].pending);
  const prepared = stateRead(unpack(ctx).at(-1));
  verifyState(prepared, pub[k - 1]);
  if (lifecycleCheck) await lifecycleCheck("authorize-credit");
  const succ = signState(change(prepared[0], x, 0n), ys[k - 1]);
  const sw = stateWire(succ),
    m = pack(ctx, sw);
  // The terminal signer already verified the predecessor for this same release.
  assert(change(prepared[0], x, 0n).equals(succ[0]));
  verifyState(succ, pub[k - 1]);
  let chain = [sign(r[k], "release", m)];
  const terminalMs = performance.now() - termStart;
  for (let j = k - 1; j >= 1; j--) {
    const frame = await wire.send(
      "release",
      releaseTick(j + 1, timetable),
      pack(m, ...chain),
    );
    const [msg, ...ss] = unpack(frame);
    assert(msg.equals(m));
    const [cc, ssucc] = unpack(msg);
    assert(cc.equals(ctx));
    verifyUpdate(stateRead(oldDest), stateRead(ssucc), x, 0n, pub[k - 1]);
    suffix(r, j + 1, msg, ss);
    const edge = edges[j - 1];
    assert(edge.pending);
    if (scheduled)
      assert(
        performance.now() - wire.start < cuts[j + 1],
        "public lock cutoff",
      );
    let downstreamSuffix = ss;
    if (publicChannel) {
      const recovered = await publicChannel.exercise(j, msg, ss);
      assert(recovered.message.equals(msg));
      suffix(r, j + 1, recovered.message, recovered.suffix);
      downstreamSuffix = recovered.suffix;
    }
    edge.left -= x;
    edge.right += x;
    delete edge.pending;
    chain = [sign(r[j], "release", msg), ...downstreamSuffix];
  }
  const fin = pack(digest(lock), u(a), m, pack(...chain));
  suffix(r, 1, m, chain);
  const delivered = await wire.send(
    "release",
    timetable.final,
    pack(m, pack(...chain), sign(r[1], "final", fin)),
  );
  const [rm, sc, fs] = unpack(delivered);
  assert(rm.equals(m));
  verify(r[1].id, "final", fin, fs);
  verifyUpdate(stateRead(oldDest), stateRead(unpack(rm)[1]), x, 0n, pub[k - 1]);
  suffix(r, 1, rm, unpack(sc));
  const finalizedAt = performance.now() - wire.start;
  let recoveredMessage = rm,
    recoveredSuffix = sc;
  if (lifecycleCheck) await lifecycleCheck("finalize");
  if (exercise) {
    // Withhold the payer's final signature. Cash uses the evidence recovered from the ledger.
    const recovered = await exercise(signedLock, rm, unpack(sc));
    assert(recovered.message.equals(rm));
    suffix(r, 1, recovered.message, recovered.suffix);
    recoveredMessage = recovered.message;
    recoveredSuffix = pack(...recovered.suffix);
  } else {
    const cf = await wire.send("release", timetable.counter, sign(r[0], "final", fin));
    verify(r[0].id, "final", fin, cf);
    if (onFinalized) await onFinalized({signedLock, message: rm, suffix: unpack(sc), userFinal: cf, relayFinal: fs});
  }
  verifyUpdate(from.state, acceptedDebit, -x, delta, pub[0]);
  payer.v -= x;
  payer.ver = a;
  payer.r = opening;
  payer.state = acceptedDebit;
  f.pending = null;
  if (lifecycleCheck) await lifecycleCheck("cash-send");
  const [cm, cc] = unpack(
    await wire.send("cash", timetable.cash, pack(recoveredMessage, recoveredSuffix)),
  );
  if (lifecycleCheck) await lifecycleCheck("cash-receive");
  const cashSent = performance.now() - wire.start;
  const [cashCtx, next] = unpack(cm);
  const [ee, ss, , prefix, ax, , pd] = unpack(cashCtx);
  assert(
    ee.equals(ep) &&
      ss.equals(payee.pending.sid) &&
      num(ax) === x &&
      pd.equals(stateWire(dest.state)),
  );
  assert(unpack(prefix).at(-1).equals(r[k].id));
  const terminal = stateRead(next);
  verifyUpdate(dest.state, terminal, x, 0n, pub[k - 1]);
  suffix(r, 1, cm, unpack(cc));
  const fresh = refresh(terminal);
  payee.state = fresh.state;
  payee.v += x;
  payee.r = mod(payee.r + dest.delta + fresh.delta);
  delete payee.pending;
  const elapsed = performance.now() - wire.start;
  if (scheduled) {
    assert(
      finalizedAt >= timetable.release && finalizedAt <= cuts[0],
      "finalization slot",
    );
    assert(cashSent - finalizedAt <= timetable.syncBound, "observed synchronization");
    assert(
      elapsed - cashSent <= timetable.anonymousBound && elapsed < timetable.prep,
      "observed delivery",
    );
  }
  // Independent postcondition checks fall outside the timing interval.
  assert.equal(payer.v, payerBefore - x);
  assert.equal(payee.v, payeeBefore + x);
  assert.equal(candidates[1 - recipient].v, other);
  assert(commit(payer.v, payer.d, payer.ver, payer.r).equals(payer.state[0]));
  assert(commit(payee.v, payee.d, payee.ver, payee.r).equals(payee.state[0]));
  return {
    k,
    ...(scheduled
      ? {
          finalized_ms: finalizedAt,
          cash_sent_ms: cashSent,
          sync_ms: cashSent - finalizedAt,
          delivery_ms: elapsed - cashSent,
        }
      : {}),
    width: f.width,
    elapsed_ms: elapsed,
    network_ms: wire.network_ms,
    local_processing_ms: elapsed-wire.network_ms,
    wait_ms: wire.wait,
    work_ms: elapsed - wire.wait,
    terminal_ms: terminalMs,
    bytes: wire.bytes,
    frames: wire.frames,
    max_dispatch_lateness_ms: wire.jitter,
    ...Object.fromEntries(
      Object.entries(wire.phases).map(([p, b]) => [p + "_bytes", b]),
    ),
  };
}
module.exports = { fixture, payment, T };
