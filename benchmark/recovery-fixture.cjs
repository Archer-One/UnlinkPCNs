"use strict";

// Helpers for the local native-crypto/EVM recovery integration experiment.
// Runtime private keys and commitment openings are never written by this module.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createHash } = require("node:crypto");
const { SigningKey } = require("ethers");
const c = require("./crypto.cjs");
const u = require("./unlink-network.cjs");

const hex = (value) => "0x" + Buffer.from(value).toString("hex");
const uint64 = (value) => c.bytes(BigInt(value), 8);
const point = (value) => {
  const { x, y } = value.toAffine();
  return typeof x === "bigint" ? [x, y] : [x.c1, x.c0, y.c1, y.c0];
};
const stateSignature = (state) => state.slice(1).map(point);
const sha256 = (value) => createHash("sha256").update(value).digest("hex");

function nativeFixture(accounts, relays = 3) {
  assert([1, 3].includes(relays), "this integration fixture uses one or three relays");
  assert(accounts.length >= relays + 3, "enough ephemeral local actors");
  const fixture = u.fixture(relays, 8);
  fixture.users = accounts.slice(0, relays + 3).map(({ address, secretKey }) => ({
    key: new SigningKey(secretKey),
    id: Buffer.from(address.slice(2), "hex"),
  }));
  fixture.h = 0n;
  for (const [state, issuer] of [[fixture.payer, fixture.ys[0]],
    ...fixture.candidates.map((state) => [state, fixture.ys[relays - 1]])]) {
    state.ver = 0n;
    state.state = c.signState(c.commit(state.v, state.d, 0n, state.r), issuer);
    c.verifyState(state.state, c.mul(c.G, issuer));
  }
  return fixture;
}

class NativeCapture {
  constructor(fixture, onPacket = null) {
    this.fixture = fixture;
    this.onPacket = onPacket;
    this.counts = {};
    this.frames = {};
  }
  async send(src, dst, anonymous, packet) {
    const [label, body] = c.unpack(packet);
    const phase = label.toString();
    const index = this.counts[phase] || 0;
    this.counts[phase] = index + 1;
    if (!this.frames[phase]) this.frames[phase] = [];
    this.frames[phase].push(Buffer.from(body));
    if (this.onPacket) {
      const replacement = await this.onPacket({ phase, index, src, dst, anonymous,
        body: Buffer.from(body), packet: Buffer.from(packet) }, this);
      if (replacement) return replacement;
    }
    return Buffer.from(packet);
  }
  payerLock() {
    const setup = this.frames.setup || [], locks = this.frames.lock || [];
    assert(setup.length >= 2 && locks.length >= 4, "native jointly signed payer lock exists");
    const [epoch, session, amount, releaseCutoff, preparationCutoff] = c.unpack(setup[0]);
    const [context, predecessorWire, version, rangeProof] = c.unpack(locks[0]);
    const [attempt, candidateWire] = c.unpack(locks[1]);
    const [ctxEpoch, ctxSession, paymentId, identities, ctxAmount, deadlines, receiverWire] =
      c.unpack(context);
    assert(epoch.equals(ctxEpoch) && session.equals(ctxSession) && amount.equals(ctxAmount));
    const lock = c.pack(this.fixture.payer.cid, version, attempt, amount, context,
      predecessorWire, candidateWire, releaseCutoff);
    c.verify(this.fixture.users[0].id, "payer-lock", lock, locks[2]);
    c.verify(this.fixture.users[1].id, "payer-lock", lock, locks[3]);
    const predecessor = c.stateRead(predecessorWire), candidate = c.stateRead(candidateWire);
    c.verifyRange(predecessor[0], this.fixture.payer.d, c.num(version), c.num(amount),
      this.fixture.payer.cap, context, rangeProof);
    c.verifyUpdate(predecessor, candidate, -c.num(amount), c.num(attempt) - c.num(version),
      this.fixture.pub[0]);
    return {
      lock, payerSignature: Buffer.from(locks[2]), relaySignature: Buffer.from(locks[3]),
      context, session, paymentId, epoch: c.num(epoch), amount: c.num(amount),
      predecessorVersion: c.num(version), attempt: c.num(attempt), predecessor, candidate,
      recipientPredecessor: c.stateRead(receiverWire), rangeProof,
      identities: c.unpack(identities), deadlines: c.unpack(deadlines).map(c.num),
      releaseCutoff: c.num(releaseCutoff), preparationCutoff: c.num(preparationCutoff),
    };
  }
  release(message, suffix, first) {
    const lock = this.payerLock();
    const [context, successorWire] = c.unpack(message);
    assert(context.equals(lock.context), "release context matches the native lock");
    const successor = c.stateRead(successorWire);
    c.verifyUpdate(lock.recipientPredecessor, successor, lock.amount, 0n,
      this.fixture.pub[this.fixture.k - 1]);
    assert.equal(suffix.length, this.fixture.k + 1 - first, "complete native release suffix");
    for (let i = first; i <= this.fixture.k; i++)
      c.verify(this.fixture.users[i].id, "release", message, suffix[i - first]);
    return { context, successor, suffix, message };
  }
}

class TransactionLog {
  constructor(directory, engine) {
    this.directory = path.resolve(directory);
    this.engine = engine;
    this.filename = path.join(this.directory, "gas.jsonl");
    fs.mkdirSync(this.directory, { recursive: true });
    fs.writeFileSync(this.filename, "", { flag: "wx" });
    this.records = [];
  }
  write(record) {
    this.records.push(record);
    fs.appendFileSync(this.filename, JSON.stringify(record) + "\n");
  }
  async receipt(scenario, operation, transaction, expectedStatus = 1, metadata = {}) {
    try { await transaction.wait(); } catch (error) {
      if (expectedStatus !== 0) throw error;
    }
    const receipt = await this.engine.request({ method: "eth_getTransactionReceipt",
      params: [transaction.hash] });
    assert(receipt, "mined transaction has a receipt");
    const block = await this.engine.request({ method: "eth_getBlockByHash",
      params: [receipt.blockHash, false] });
    const status = Number(BigInt(receipt.status));
    const record = {
      type: "transaction", scenario, operation, ...metadata,
      expected_status: expectedStatus, status,
      transaction_hash: receipt.transactionHash,
      block_number: Number(BigInt(receipt.blockNumber)),
      block_timestamp: Number(BigInt(block.timestamp)),
      gas_used: Number(BigInt(receipt.gasUsed)),
      effective_gas_price_wei: BigInt(receipt.effectiveGasPrice).toString(),
      receipt,
    };
    this.write(record);
    assert.equal(status, expectedStatus, `${scenario}: ${operation} transaction status`);
    return record;
  }
}

module.exports = { hex, uint64, point, stateSignature, sha256, nativeFixture,
  NativeCapture, TransactionLog };
