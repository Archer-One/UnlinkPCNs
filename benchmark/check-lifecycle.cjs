"use strict";
// Correctness evidence only. No Tor, wall-clock inclusion guarantee, deployment
// workload or performance numbers are inferred from this deterministic harness.
const assert = require("node:assert/strict");
const { randomBytes, createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const c = require("./crypto.cjs");
const { payment, T } = require("./unlink-network.cjs");
const { releaseTick } = require("./schedule.cjs");
const { LocalClock, LocalLedger, Lifecycle, admittedPayment, privateState, fixture, hex } =
  require("./lifecycle.cjs");

const checks = [];
const counts = { native_payments_completed: 0, native_rollbacks: 0,
  native_late_cash_rejections: 0,
  withheld_release_messages: 0, public_edges_exercised: 0, payer_locks_exercised: 0 };
function checked(name, body) {
  return Promise.resolve().then(body).then(() => {
    checks.push({ name, passed: true });
    process.stdout.write(`PASS ${name}\n`);
  });
}
function environment(k = 3) {
  const clock = new LocalClock();
  const ledger = new LocalLedger(clock);
  const lifecycle = new Lifecycle({ clock, ledger });
  const f = fixture(k, 64);
  register(lifecycle, f);
  return { clock, ledger, lifecycle, f };
}
function register(lifecycle, f) {
  for (const id of [f.payer.cid, ...f.candidates.map((s) => s.cid), ...f.edges.map((s) => s.id)])
    lifecycle.register(id);
}
function request(f, round = 1) {
  return { sender: f.payer.cid, receiver: f.candidates[0].cid,
    payer: f.users[0].id, round, sid: randomBytes(32), amount: 3n, authenticated: true };
}
function consent(e, req) { e.lifecycle.consent(req.receiver, req.round, req.payer, req.amount); }
function monitor(e, req) {
  const initiation = req.round * e.lifecycle.epoch;
  e.lifecycle.monitor(req.sender, initiation);
  e.lifecycle.monitor(req.receiver, initiation);
}
function balances(f) { return [f.payer.v, f.candidates[0].v, ...f.edges.flatMap((e) => [e.left, e.right])]; }
function paymentOutcome(f, before, amount = 3n) {
  const after = balances(f);
  assert.equal(after[0], before[0] - amount);
  assert.equal(after[1], before[1] + amount);
  for (let i = 2; i < before.length; i += 2) {
    assert.equal(after[i], before[i] - amount);
    assert.equal(after[i + 1], before[i + 1] + amount);
    assert.equal(after[i] + after[i + 1], before[i] + before[i + 1]);
  }
  assert(!f.pending && !f.candidates[0].pending && f.edges.every((e) => !e.pending));
  counts.native_payments_completed++;
}

(async () => {
  c.setRangeScheme("bp++");
  c.resetRangeMetrics();

  await checked("unauthorized and out-of-window requests never read balances, pending or dispute state", () => {
    const e = environment(), req = request(e.f);
    consent(e, req);
    let reads = 0;
    const forbidden = () => { reads++; throw Error("private state was touched"); };
    // Accessor traps cover lifecycle state, in addition to the balance callback.
    for (const id of [req.sender, req.receiver]) {
      const state = e.lifecycle.channels.get(hex(id));
      for (const key of ["pending", "closing", "watermark"])
        Object.defineProperty(state, key, { get: forbidden });
    }
    const silent = (r) => assert.deepEqual(e.lifecycle.receive(r, forbidden), { accepted: false, silent: true });
    e.clock.advance(999); silent(req);
    e.clock.advance(1000);
    silent({ ...req, payer: randomBytes(32) });
    silent({ ...req, amount: 4n });
    silent({ ...req, authenticated: false });
    silent({ ...req, round: 2 });
    e.clock.advance(1101);
    silent({ ...req, sentAt: 1000 }); // Sender timestamps cannot reopen the window.
    assert.equal(reads, 0);
    assert.equal(e.lifecycle.privateReads, 0);
  });

  await checked("fixed private round consent and status watermark precede actual native payment", async () => {
    const e = environment(), req = request(e.f);
    consent(e, req);
    assert.throws(() => consent(e, { ...req, payer: randomBytes(32) }), /immutable/);
    e.lifecycle.monitor(req.sender, 0); e.lifecycle.monitor(req.receiver, 0);
    e.clock.advance(1000);
    assert.equal(e.lifecycle.receive(req, () => { throw Error("read before watermark"); }).reason,
      "status-watermark");
    assert.throws(() => e.lifecycle.monitor(req.receiver, 1001), /future/);
    monitor(e, req);
    const before = balances(e.f);
    const result = await admittedPayment(e.lifecycle, e.f, req);
    assert(result.token.accepted && result.result.frames > 0);
    paymentOutcome(e.f, before);
    assert.deepEqual(e.lifecycle.receive({ ...req, sid: randomBytes(32) }, () => {
      throw Error("second round admission touched private state");
    }), { accepted: false, silent: true });
  });

  await checked("an admitted channel or payer identity cannot be substituted for the native fixture", async () => {
    const e = environment(), other = fixture(2, 64), req = request(other);
    register(e.lifecycle, other); consent(e, req);
    e.clock.advance(1000); monitor(e, req);
    const before = balances(e.f), reads = e.lifecycle.privateReads;
    assert.deepEqual(await admittedPayment(e.lifecycle, e.f, req), { accepted: false, silent: true });
    const matching = request(e.f);
    assert.deepEqual(await admittedPayment(e.lifecycle, e.f,
      { ...matching, payer: other.users[0].id }), { accepted: false, silent: true });
    assert.deepEqual(await admittedPayment(e.lifecycle, e.f,
      { ...matching, receiver: e.f.candidates[1].cid }), { accepted: false, silent: true });
    assert.deepEqual(balances(e.f), before);
    assert.equal(e.lifecycle.privateReads, reads);
  });

  await checked("native pending operation blocks later rounds while an independent channel completes", async () => {
    const e = environment(), req = request(e.f), next = request(e.f, 2);
    const independent = fixture(2, 64), other = request(independent, 2);
    register(e.lifecycle, independent);
    consent(e, req); consent(e, next); consent(e, other);
    e.clock.advance(1000); monitor(e, req);
    let resume, announce;
    const held = new Promise((resolve) => { resume = resolve; });
    const reached = new Promise((resolve) => { announce = resolve; });
    const before = balances(e.f);
    const running = admittedPayment(e.lifecycle, e.f, req,
      { onFinalized: async () => { announce(); await held; } });
    await reached;
    assert(e.f.pending && e.f.candidates[0].pending, "actual cryptographic path is suspended");
    const token = e.lifecycle.channels.get(hex(req.sender)).pending;
    const originalDeadline = token.deadline;
    e.clock.advance(2000); monitor(e, next); monitor(e, other);
    const denied = await admittedPayment(e.lifecycle, e.f, next);
    assert.equal(denied.reason, "pending-operation");
    const otherBefore = balances(independent);
    await admittedPayment(e.lifecycle, independent, other);
    paymentOutcome(independent, otherBefore);
    e.lifecycle.continuation(token); // Admitted continuations remain valid outside [1000,1100].
    assert.equal(token.deadline, originalDeadline);
    resume(); await running; paymentOutcome(e.f, before);
    const retry = request(e.f, 3);
    consent(e, retry); e.clock.advance(3000); monitor(e, retry);
    const retryBefore = balances(e.f);
    await admittedPayment(e.lifecycle, e.f, retry); paymentOutcome(e.f, retryBefore);
  });

  await checked("native rollback retains the preparation horizon and consumes the attempted version", async () => {
    const e = environment(), req = request(e.f);
    consent(e, req); e.clock.advance(1000); monitor(e, req);
    const before = balances(e.f), version = e.f.payer.ver;
    const { token, result } = await admittedPayment(e.lifecycle, e.f, req, { expireLock: true });
    assert(result.signedLock && result.version > version);
    assert.deepEqual(balances(e.f), before);
    assert.equal(e.f.payer.ver, version);
    assert.equal(e.f.h, result.version);
    assert.equal(e.ledger.payerClaims.size, 0, "an authenticated candidate alone is not finalized");
    assert.throws(() => e.lifecycle.expire(token), /unexpired/);
    e.clock.advance(token.deadline);
    assert.throws(() => e.lifecycle.continuation(token), /horizon/);
    e.lifecycle.expire(token);
    counts.native_rollbacks++;
    const retryRound = Math.floor(e.clock.now / e.lifecycle.epoch) + 1;
    const retry = request(e.f, retryRound);
    consent(e, retry); e.clock.advance(retryRound * e.lifecycle.epoch); monitor(e, retry);
    await admittedPayment(e.lifecycle, e.f, retry);
    assert(e.f.payer.ver > result.version, "rolled-back attempt number is never reused");
    paymentOutcome(e.f, before);
  });

  await checked("close preserves an in-flight native attempt but permanently stops new rounds", async () => {
    const e = environment(), req = request(e.f), next = request(e.f, 2);
    consent(e, req); consent(e, next);
    e.clock.advance(1000); monitor(e, req);
    let resume, announce;
    const held = new Promise((resolve) => { resume = resolve; });
    const reached = new Promise((resolve) => { announce = resolve; });
    const before = balances(e.f);
    const running = admittedPayment(e.lifecycle, e.f, req,
      { onFinalized: async () => { announce(); await held; } });
    await reached;
    const token = e.lifecycle.channels.get(hex(req.sender)).pending;
    const deadline = token.deadline;
    e.clock.advance(1050);
    const closeAt = e.lifecycle.startClose(req.sender);
    e.lifecycle.startClose(req.receiver);
    assert.throws(() => e.lifecycle.settle(req.sender), /outstanding/);
    e.lifecycle.continuation(token);
    e.clock.advance(2000); monitor(e, next);
    assert.equal(e.lifecycle.startClose(req.sender), closeAt, "repeat close does not reset response time");
    assert.equal((await admittedPayment(e.lifecycle, e.f, next)).reason, "closing-or-inactive");
    assert.throws(() => e.ledger.eligible(req.sender, 2000), /post-close/);
    assert.equal(token.deadline, deadline);
    resume(); await running; paymentOutcome(e.f, before);
    e.lifecycle.settle(req.sender); e.lifecycle.settle(req.receiver);
    assert.throws(() => e.lifecycle.register(req.sender), /reactivation/);
    assert.throws(() => e.ledger.open(req.sender), /reopened/);
    assert.throws(() => e.ledger.eligible(req.sender, 1000), /permanently closed/);
  });

  await checked("close-before-notice is rejected by the initiation watermark", () => {
    const e = environment(), req = request(e.f, 2);
    consent(e, req);
    e.clock.advance(1500); e.ledger.close(req.sender); // Notification has not yet reached local state.
    e.clock.advance(2000);
    assert.equal(e.lifecycle.receive(req, () => { throw Error("private read without watermark"); }).reason,
      "status-watermark");
    monitor(e, req);
    assert.equal(e.lifecycle.receive(req, () => { throw Error("private read on closing channel"); }).reason,
      "closing-or-inactive");
    assert.throws(() => e.ledger.eligible(req.sender, 2000), /post-close/);
  });

  await checked("native resumed or delivered Cash after expiry cannot credit the recipient", async () => {
    for (const delayAt of ["finalization-callback", "cash-transport"]) {
      const e = environment(), req = request(e.f);
      consent(e, req); e.clock.advance(1000); monitor(e, req);
      const before = balances(e.f);
      const options = delayAt === "finalization-callback" ? {
        onFinalized: async () => {
          const token = e.lifecycle.channels.get(hex(req.sender)).pending;
          e.clock.advance(token.deadline);
        },
      } : { transport: { async send(src, dst, anonymous, packet) {
        if (c.unpack(packet)[0].toString() === "cash") {
          const token = e.lifecycle.channels.get(hex(req.sender)).pending;
          e.clock.advance(token.deadline);
        }
        return Buffer.from(packet);
      } } };
      await assert.rejects(admittedPayment(e.lifecycle, e.f, req, options), /horizon/);
      assert.equal(e.f.payer.v, before[0] - req.amount, "already finalized debit remains in force");
      assert.equal(e.f.candidates[0].v, before[1], "expired preparation cannot accept new credit");
      assert(e.f.candidates[0].pending, "late Cash does not clear preparation as accepted");
      counts.native_late_cash_rejections++;
    }
  });

  await checked("native multi-hop withheld releases and payer final-signature withholding recover from local ledger evidence", async () => {
    const e = environment(4), req = request(e.f);
    consent(e, req); e.clock.advance(1000); monitor(e, req);
    const token = e.lifecycle.receive(req, () => privateState(e.f));
    assert(token.accepted);
    const adapter = e.ledger.bind(e.f, token);
    const reserve = adapter.reserve.bind(adapter);
    adapter.reserve = async (i, ...args) => {
      await reserve(i, ...args);
      // A close during forward execution cannot release a reserved edge's
      // collateral. Its pre-close attempt can still exercise its original claim.
      const id = e.f.edges[i - 1].id;
      e.ledger.close(id);
      assert.throws(() => e.ledger.settle(id), /reservation survives close/);
    };
    const before = balances(e.f);
    let releaseIndex = 0, finalEvidence;
    const transport = { async send(src, dst, anonymous, packet) {
      const [phase, body] = c.unpack(packet);
      if (phase.toString() === "release" && releaseIndex++ < e.f.k - 1) {
        const [message, ...suffix] = c.unpack(body);
        const sender = e.f.k - (releaseIndex - 1);
        e.clock.advance(token.initiation + releaseTick(sender));
        // The direct message is suppressed. Its holder instead exercises its
        // reserved incoming claim; its predecessor recovers the published suffix.
        await adapter.exercise(sender - 1, message, suffix);
        const recovered = adapter.recover(sender - 1);
        counts.withheld_release_messages++;
        return c.pack(phase, c.pack(recovered.message, ...recovered.suffix));
      }
      return Buffer.from(packet);
    } };
    const result = await payment(e.f, { epochIndex: req.round, sessionId: req.sid,
      transport, publicChannel: adapter,
      exercise: async (signedLock, message, suffix) => {
        e.clock.advance(token.initiation + T.counter);
        finalEvidence = { signedLock, message, suffix };
        return adapter.exercisePayer(signedLock, message, suffix);
      } });
    assert(result.frames > 0);
    e.lifecycle.monitor(req.sender, e.clock.now);
    e.lifecycle.finish(token);
    paymentOutcome(e.f, before);
    assert.equal(e.ledger.claims.size, 3);
    assert.equal(e.ledger.payerClaims.size, 1);
    assert.equal(e.lifecycle.channels.get(hex(req.sender)).closing, true,
      "dispute resolution does not reactivate the payer channel");
    const { signedLock, message, suffix } = finalEvidence;
    await adapter.exercisePayer(signedLock, message, suffix);
    assert.equal(e.ledger.payerClaims.size, 1, "replay cannot debit twice");
    const tampered = suffix.map((s) => Buffer.from(s)); tampered[0][0] ^= 1;
    await assert.rejects(adapter.exercisePayer(signedLock, message, tampered));
    assert.throws(() => adapter.verifyRelease(message, suffix.slice(1), 1), /complete release/);
    e.clock.advance(token.deadline + 1);
    const recovered = adapter.recover(1);
    assert(recovered.message.equals(message), "timely evidence remains retrievable after cutoff");
    assert.throws(() => e.lifecycle.continuation(token), /authenticated admitted/);
    for (const edge of e.f.edges)
      assert.throws(() => e.ledger.eligible(edge.id, e.clock.now), /post-close/);
    counts.public_edges_exercised += e.ledger.claims.size;
    counts.payer_locks_exercised += e.ledger.payerClaims.size;
  });

  const metrics = c.rangeMetrics();
  assert(metrics.prove_ms > 0 && metrics.verify_ms > 0 && metrics.proof_bytes > 0,
    "the native BP++ proving and verification paths must have executed");
  const output = {
    schema: "unlinkpcn-lifecycle-validation-v1",
    generated_at: new Date().toISOString(),
    environment: { node: process.version, platform: process.platform, arch: process.arch },
    source_sha256: Object.fromEntries([
      "benchmark/lifecycle.cjs", "benchmark/check-lifecycle.cjs", "benchmark/unlink-network.cjs",
      "benchmark/crypto.cjs", "benchmark/crypto-or.cjs", "benchmark/schedule.cjs",
    ].map((name) => [name, createHash("sha256")
      .update(fs.readFileSync(path.resolve(__dirname, "..", name))).digest("hex")])),
    status: "passed",
    scope: "Executable lifecycle and actual native cryptographic payment-path correctness checks",
    adapters: { clock: "local deterministic logical clock", ledger: "local deterministic in-memory ledger",
      status_monitor: "explicit local watermark delivery", transport: "in-memory authenticated-message harness" },
    cryptography: { implementation: "benchmark/crypto.cjs with native.node BP++/BN254 operations and the existing ECDSA signature path",
      range_proof_path_executed: true, proof_bytes: metrics.proof_bytes },
    counts, checks,
    limitations: [
      "No Tor or real network is used in this validation; existing measurement datasets are unchanged.",
      "The clock, monitoring, inclusion and notification bounds are assumptions of the local adapters, not measured deployment guarantees.",
      "This is a functional adapter around the native prototype, not an integrated production node or end-to-end EVM/Tor deployment.",
      "The local ledger does not implement the full close response, drain or payout-delay windows; those are outside this component harness.",
      "Public recovery verifies real protocol signatures and successor relations in a local ledger; separate contract tests cover EVM behavior.",
      "The harness supplies authenticated endpoint identities and pre-agreed private consent; it does not implement anonymous consent negotiation or establish a workload anonymity-set size."
    ],
  };
  const destination = path.resolve(__dirname, "../validation/lifecycle.json");
  fs.mkdirSync(path.dirname(destination), { recursive: true });
  fs.writeFileSync(destination, JSON.stringify(output, null, 2) + "\n");
  process.stdout.write(`Wrote ${destination}\n`);
})().catch((error) => { console.error(error); process.exitCode = 1; });
