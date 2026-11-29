"use strict";

// Executable admission/lifecycle adapter for correctness tests. The clock,
// channel-status monitor and ledger below are LOCAL deterministic adapters;
// they do not establish network, inclusion or notification bounds.
const assert = require("node:assert/strict");
const c = require("./crypto.cjs");
const { fixture, payment, T } = require("./unlink-network.cjs");
const { admit } = require("./schedule.cjs");
const hex = (x) => Buffer.isBuffer(x) ? x.toString("hex") : String(x);

class LocalClock {
  constructor(now = 0) { this.now = now; }
  advance(to) {
    assert(Number.isSafeInteger(to) && to >= this.now, "monotone local clock");
    this.now = to;
  }
}

class LocalLedger {
  constructor(clock) {
    this.clock = clock;
    this.channels = new Map();
    this.claims = new Map();
    this.payerClaims = new Map();
    this.reservations = new Map();
    this.events = [];
  }
  open(id, activeAt = this.clock.now) {
    const key = hex(id);
    assert(!this.channels.has(key), "channel cannot be reopened");
    this.channels.set(key, { activeAt, closeAt: null, closed: false });
  }
  status(id, through) {
    assert(through <= this.clock.now, "status cannot cover the future");
    const state = this.channels.get(hex(id));
    assert(state, "unknown channel");
    return Object.freeze({ ...state, through });
  }
  close(id) {
    const state = this.channels.get(hex(id));
    assert(state, "unknown channel");
    if (state.closeAt === null) state.closeAt = this.clock.now;
    return state.closeAt;
  }
  settle(id) {
    const state = this.channels.get(hex(id));
    assert(state && state.closeAt !== null, "close must start before settlement");
    assert(![...this.reservations.values()].some((record) =>
      hex(record.id) === hex(id) && !record.satisfied && this.clock.now <= record.cutoff),
    "existing conditional reservation survives close until satisfaction or expiry");
    state.closed = true;
  }
  eligible(id, initiation) {
    const state = this.channels.get(hex(id));
    assert(state && state.activeAt <= initiation, "inactive at initiation");
    assert(!state.closed, "channel is permanently closed");
    assert(state.closeAt === null || initiation <= state.closeAt,
      "post-close initiation is not enforceable");
  }
  bind(f, token, timetable = T) {
    const ledger = this;
    const route = f.users.slice(0, f.k + 1);
    const cuts = admit(f.k, timetable);
    function release(message, signatures, first) {
      const [ctx, successor] = c.unpack(message);
      const [epoch, sid, , identities, amount, deadlines, predecessor] = c.unpack(ctx);
      assert.equal(Number(c.num(epoch)), token.round, "bound initiation round");
      assert.equal(hex(sid), token.sid, "bound admitted session");
      assert.equal(c.num(amount), token.amount, "bound approved amount");
      assert(c.pack(...route.map((p) => p.id)).equals(identities), "bound route");
      assert(c.pack(...cuts.map((n) => c.bytes(BigInt(n), 8))).equals(deadlines),
        "bound unextended deadlines");
      c.verifyUpdate(c.stateRead(predecessor), c.stateRead(successor),
        token.amount, 0n, f.pub[f.k - 1]);
      assert.equal(signatures.length, f.k + 1 - first, "complete release suffix");
      for (let i = first; i <= f.k; i++)
        c.verify(route[i].id, "release", message, signatures[i - first]);
      return ctx;
    }
    const records = new Map();
    return {
      async reserve(i, terms, leftSignature, rightSignature) {
        const [id, ctx, left, right, amount, position] = c.unpack(terms);
        assert(id.equals(f.edges[i - 1].id) && left.equals(route[i].id) &&
          right.equals(route[i + 1].id), "registered edge and endpoints");
        assert.equal(c.num(amount), token.amount);
        assert.equal(Number(c.num(position)), i + 1);
        c.verify(left, "edge-lock", terms, leftSignature);
        c.verify(right, "edge-lock", terms, rightSignature);
        ledger.eligible(id, token.initiation);
        if (i === 1) ledger.eligible(f.payer.cid, token.initiation);
        else assert(records.has(i - 1), "incoming reservation precedes outgoing liability");
        assert(!records.has(i), "one reservation per edge/session");
        const record = { id, ctx, cutoff: token.initiation + cuts[i + 1], satisfied: false };
        records.set(i, record);
        ledger.reservations.set(`${token.sid}:${i}`, record);
        ledger.events.push({ event: "edge-reserved", edge: i });
      },
      async exercise(i, message, signatures) {
        const ctx = release(message, signatures, i + 1);
        const record = records.get(i);
        assert(record && record.ctx.equals(ctx), "matching reserved edge");
        ledger.eligible(record.id, token.initiation);
        const key = `${token.sid}:${i}`;
        if (!record.satisfied) {
          assert(ledger.clock.now <= record.cutoff, "late evidence cannot revive a claim");
          ledger.close(record.id); // A dispute proceeds toward closure, never reactivation.
          record.satisfied = true;
          ledger.claims.set(key, { message: Buffer.from(message), suffix: signatures.map(Buffer.from) });
          ledger.events.push({ event: "edge-exercised", edge: i });
        } else {
          assert(ledger.claims.get(key).message.equals(message), "same claim on replay");
        }
        return this.recover(i);
      },
      recover(i) {
        const result = ledger.claims.get(`${token.sid}:${i}`);
        assert(result, "no publicly recoverable evidence");
        ledger.events.push({ event: "evidence-recovered", edge: i });
        return { message: Buffer.from(result.message), suffix: result.suffix.map(Buffer.from) };
      },
      async exercisePayer(signedLock, message, signatures) {
        const ctx = release(message, signatures, 1);
        const [cid, version, attempt, amount, lockCtx, predecessor, candidate, cutoff] =
          c.unpack(signedLock.lock);
        assert(cid.equals(f.payer.cid) && lockCtx.equals(ctx), "bound payer channel/context");
        assert.equal(c.num(amount), token.amount);
        assert.equal(Number(c.num(cutoff)), cuts[0]);
        c.verify(route[0].id, "payer-lock", signedLock.lock, signedLock.payerSignature);
        c.verify(route[1].id, "payer-lock", signedLock.lock, signedLock.relaySignature);
        c.verifyUpdate(c.stateRead(predecessor), c.stateRead(candidate),
          -token.amount, c.num(attempt) - c.num(version), f.pub[0]);
        ledger.eligible(cid, token.initiation);
        const key = `${hex(cid)}:${c.num(attempt)}`;
        if (!ledger.payerClaims.has(key)) {
          assert(ledger.clock.now <= token.initiation + cuts[0], "payer exercise cutoff");
          ledger.close(cid);
          ledger.payerClaims.set(key, { message: Buffer.from(message), suffix: signatures.map(Buffer.from) });
          ledger.events.push({ event: "payer-exercised", version: c.num(attempt).toString() });
        } else assert(ledger.payerClaims.get(key).message.equals(message), "idempotent payer claim");
        const result = ledger.payerClaims.get(key);
        return { message: Buffer.from(result.message), suffix: result.suffix.map(Buffer.from) };
      },
      verifyRelease: release,
      records,
    };
  }
}

class Lifecycle {
  constructor({ clock, ledger, epoch = 1000, window = 100, horizon = T.prep }) {
    assert(window > 0 && window < epoch);
    this.clock = clock; this.ledger = ledger;
    this.epoch = epoch; this.window = window; this.horizon = horizon;
    this.consents = new Map(); this.channels = new Map(); this.used = new Set();
    this.privateReads = 0;
  }
  register(id) {
    const key = hex(id);
    assert(!this.channels.has(key), "no reactivation of a registered channel");
    this.channels.set(key, { pending: null, closing: false, watermark: null });
    this.ledger.open(id);
  }
  monitor(id, through) {
    const channel = this.channels.get(hex(id));
    assert(channel, "unknown monitored channel");
    const status = this.ledger.status(id, through);
    assert(!channel.watermark || through >= channel.watermark.through, "monotone watermark");
    channel.watermark = status;
    if (status.closeAt !== null || status.closed) channel.closing = true;
  }
  consent(channel, round, payer, amount) {
    const key = `${hex(channel)}:${round}`;
    assert(this.clock.now <= round * this.epoch, "consent fixed before round processing");
    assert(!this.consents.has(key), "round consent is immutable");
    this.consents.set(key, { payer: hex(payer), amount: BigInt(amount) });
  }
  receive(request, readPrivate) {
    const initiation = request.round * this.epoch;
    // These checks deliberately precede channel lookup, pending/dispute lookup,
    // watermark acquisition and all balance access. A claimed sentAt is ignored.
    const consentKey = `${hex(request.receiver)}:${request.round}`;
    const consent = this.consents.get(consentKey);
    if (this.clock.now < initiation || this.clock.now > initiation + this.window ||
        !request.authenticated || !consent || consent.payer !== hex(request.payer) ||
        consent.amount !== BigInt(request.amount))
      return Object.freeze({ accepted: false, silent: true });
    if (this.used.has(consentKey)) return { accepted: false, silent: true };
    assert(Buffer.isBuffer(request.sid) && request.sid.length === 32, "fresh session label");
    const ids = [hex(request.sender), hex(request.receiver)];
    assert.equal(new Set(ids).size, 2, "separate payer and payee channels");
    const states = ids.map((id) => this.channels.get(id));
    if (states.some((state) => !state || !state.watermark ||
        state.watermark.through < initiation))
      return { accepted: false, silent: false, reason: "status-watermark" };
    if (states.some((state) => state.closing || state.watermark.closed ||
        state.watermark.closeAt !== null || state.watermark.activeAt > initiation))
      return { accepted: false, silent: false, reason: "closing-or-inactive" };
    if (states.some((state) => state.pending))
      return { accepted: false, silent: false, reason: "pending-operation" };
    this.privateReads++;
    const privateState = readPrivate();
    if (privateState.pending || privateState.payerBalance < consent.amount ||
        privateState.payeeBalance + consent.amount > privateState.payeeCapacity)
      return { accepted: false, silent: false, reason: "private-eligibility" };
    const token = Object.freeze({ accepted: true, round: request.round,
      initiation, sid: hex(request.sid), amount: consent.amount,
      deadline: initiation + this.horizon, channels: Object.freeze(ids) });
    for (const state of states) state.pending = token;
    this.used.add(consentKey);
    return token;
  }
  continuation(token) {
    assert(token.accepted && token.channels.every((id) =>
      this.channels.get(id).pending === token), "authenticated admitted continuation");
    assert(this.clock.now < token.deadline, "original horizon is not extended");
    for (const id of token.channels) this.ledger.eligible(id, token.initiation);
    return token;
  }
  finish(token) {
    for (const id of token.channels) {
      const state = this.channels.get(id);
      assert(state.pending === token, "matching lifecycle operation");
      state.pending = null;
    }
  }
  expire(token) {
    assert(this.clock.now >= token.deadline, "unexpired preparation remains reserved");
    this.finish(token);
  }
  startClose(id) {
    this.channels.get(hex(id)).closing = true;
    return this.ledger.close(id);
  }
  settle(id) {
    const state = this.channels.get(hex(id));
    assert(state.closing && !state.pending, "settlement waits for outstanding operation");
    this.ledger.settle(id);
  }
}

function privateState(f, recipient = 0) {
  const payee = f.candidates[recipient];
  return { pending: Boolean(f.pending || payee.pending), payerBalance: f.payer.v,
    payeeBalance: payee.v, payeeCapacity: payee.cap };
}

async function admittedPayment(controller, f, request, options = {}) {
  const recipient = options.recipient || 0;
  assert(f.candidates[recipient], "known recipient index");
  // A token for idle channels cannot authorize a different fixture's payment.
  // These checks inspect public identifiers only, before any private state.
  if (hex(request.sender) !== hex(f.payer.cid) ||
      hex(request.receiver) !== hex(f.candidates[recipient].cid) ||
      hex(request.payer) !== hex(f.users[0].id))
    return Object.freeze({ accepted: false, silent: true });
  const token = controller.receive(request, () => privateState(f, options.recipient || 0));
  if (!token.accepted) return token;
  controller.continuation(token);
  const result = await payment(f, { ...options, epochIndex: token.round,
    amount: token.amount, sessionId: request.sid,
    lifecycleCheck: async (phase) => {
      controller.continuation(token);
      const timetable = options.timetable || T;
      const cuts = admit(f.k, timetable);
      if (phase === "authorize-lock" || phase === "finalize")
        assert(controller.clock.now < token.initiation + cuts[0], "original payer release cutoff");
      if (phase === "authorize-credit")
        assert(controller.clock.now < token.initiation + cuts[f.k], "original terminal cutoff");
    } });
  // expireLock is a driver-controlled rollback branch: retain the lifecycle
  // reservation until its original preparation horizon has actually elapsed.
  if (!options.expireLock) controller.finish(token);
  return { token, result };
}

module.exports = { LocalClock, LocalLedger, Lifecycle, admittedPayment,
  privateState, fixture, hex };
