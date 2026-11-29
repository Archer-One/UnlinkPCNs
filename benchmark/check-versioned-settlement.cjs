"use strict";
// Local component validation only. This does not produce paper benchmark data.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const { randomBytes, createHash } = require("node:crypto");
const ganache = require("ganache");
const solc = require("solc");
const { BrowserProvider, ContractFactory, SigningKey, keccak256 } = require("ethers");
const c = require("./crypto.cjs");

const output = path.resolve(process.argv[2] ||
  path.join(__dirname, "..", "validation", "versioned-settlement.json"));
const sourceNames = ["ReceivingChannel.sol", "VersionedSettlementHarness.sol"];
const sources = Object.fromEntries(sourceNames.map((name) => [name, {
  content: fs.readFileSync(path.join(__dirname, name), "utf8"),
}]));
const built = JSON.parse(solc.compile(JSON.stringify({
  language: "Solidity", sources,
  settings: {
    optimizer: { enabled: true, runs: 200 }, viaIR: true, evmVersion: "shanghai",
    outputSelection: { "*": { "*": ["abi", "evm.bytecode.object"] } },
  },
})));
const errors = (built.errors || []).filter((e) => e.severity === "error");
assert.equal(errors.length, 0, JSON.stringify(errors));
const info = built.contracts["VersionedSettlementHarness.sol"].VersionedSettlementHarness;
const point = (p) => {
  const { x, y } = p.toAffine();
  return typeof x === "bigint" ? [x, y] : [x.c1, x.c0, y.c1, y.c0];
};
const sig = (state) => state.slice(1).map(point);
const checks = [];
const pass = (scenario, check) => checks.push({ scenario, check, passed: true });
async function rejected(scenario, name, promise, reason) {
  await assert.rejects(promise, (error) => {
    if (reason) assert.equal(error.reason, reason, name + ": wrong revert");
    return true;
  });
  pass(scenario, name);
}

(async () => {
  const engine = ganache.provider({
    logging: { quiet: true },
    chain: { chainId: 1337, hardfork: "shanghai" },
    wallet: { deterministic: true }, miner: { timestampIncrement: 0 },
  });
  const scenarios = [];
  try {
    const provider = new BrowserProvider(engine);
    provider.pollingInterval = 20;
    const user = await provider.getSigner(0);
    const relay = await provider.getSigner(1);
    const stranger = await provider.getSigner(2);
    const userAddr = await user.getAddress(), relayAddr = await relay.getAddress();
    // Ganache's ephemeral fixture keys stay in memory and never enter output.
    const accounts = engine.getInitialAccounts();
    const userKey = new SigningKey(accounts[userAddr.toLowerCase()].secretKey);
    const relayKey = new SigningKey(accounts[relayAddr.toLowerCase()].secretKey);
    const contract = await new ContractFactory(info.abi, info.evm.bytecode.object, user)
      .deploy(point(c.D), point(c.R), point(c.V), point(c.G));
    await contract.waitForDeployment();
    const addr = await contract.getAddress();
    const tick = async (time) => {
      await engine.request({ method: "evm_setTime", params: [time * 1000] });
      await engine.request({ method: "evm_mine", params: [] });
    };
    const balance = async (who) => BigInt(await engine.request({
      method: "eth_getBalance", params: [who, "latest"],
    }));
    const tx = async (promise) => {
      const receipt = await (await promise).wait();
      assert.equal(receipt.status, 1);
      return receipt;
    };
    const authorize = async (debit) => {
      const digest = await contract.authorizationDigest(debit);
      return [userKey.sign(digest).serialized, relayKey.sign(digest).serialized];
    };

    for (const [index, initiator] of ["user", "relay"].entries()) {
      const scenario = initiator + "-initiated-close";
      const base = 1800000000 + index * 3600;
      const id = randomBytes(32), paymentId = randomBytes(32);
      const y = c.rand(), Y = c.mul(c.G, y);
      const d = c.mod(c.num(c.digest(c.named("domain", id))));
      let opening = c.rand(), value = 85n, version = 0n;
      let state = c.signState(c.commit(value, d, version, opening), y);
      const initial = state;
      const history = [{ operation: "fund", balance: Number(value), version: 0 }];
      const fresh = () => {
        const rerandomized = c.refresh(state);
        state = rerandomized.state;
        opening = c.mod(opening + rerandomized.delta);
        c.verifyState(state, Y);
      };
      const receive = (amount) => {
        fresh();
        const next = c.signState(c.change(state[0], amount, 0n), y);
        c.verifyUpdate(state, next, amount, 0n, Y);
        state = next;
        value += amount;
        fresh();
        assert(state[0].equals(c.commit(value, d, version, opening)));
        history.push({ operation: "receive", amount: Number(amount),
          balance: Number(value), version: Number(version) });
      };
      await tick(base + 10);
      await tx(contract.open(id, relayAddr, 170n, base + 95, point(Y),
        keccak256(c.stateWire(initial)), { value: 85n }));
      await rejected(scenario, "wrong activation terms", contract.connect(relay)
        .activate.staticCall(id, keccak256(randomBytes(32)), { value: 170n }), "activate");
      await tx(contract.connect(relay).activate(id, await contract.approval(id), { value: 170n }));
      assert.equal(await balance(addr), 255n);
      pass(scenario, "bilateral funding and activation");

      receive(12n); // 85 -> 97, still at final debit version 0.
      const oldState = state, oldOpening = opening, oldValue = value;
      fresh();
      const predecessor = state, debitAmount = 17n, nextVersion = 3n;
      const context = c.named("versioned-settlement-range", id, paymentId,
        c.bytes(version), c.bytes(nextVersion), c.bytes(debitAmount));
      const proofInput = { v: value, r: opening, d, ver: version, cap: 255n };
      const proof = c.proveRange(proofInput, predecessor[0], debitAmount, context);
      c.verifyRange(predecessor[0], d, version, debitAmount, 255n, context, proof);
      pass(scenario, "actual BP++ debit-range proof before authorization");
      assert.throws(() => c.verifyRange(predecessor[0], d, version, debitAmount,
        255n, c.named("different-range-context"), proof));
      pass(scenario, "range proof rejects a different payment context");
      assert.throws(() => c.proveRange(proofInput, predecessor[0], value + 1n, context));
      pass(scenario, "overspend rejected by off-chain proof generation");

      const successor = c.signState(c.change(predecessor[0], -debitAmount,
        nextVersion - version), y);
      c.verifyUpdate(predecessor, successor, -debitAmount, nextVersion - version, Y);
      const debit = [id, paymentId, version, nextVersion, debitAmount,
        point(predecessor[0]), point(successor[0])];
      const auth = await authorize(debit);
      const finalizeArgs = [debit, sig(predecessor), sig(successor), ...auth];
      await rejected(scenario, "relay cannot finalize without user authorization",
        contract.connect(relay).finalizeDebit.staticCall(debit, sig(predecessor),
          sig(successor), auth[1], auth[1]), "authorization");
      await rejected(scenario, "user cannot finalize without relay authorization",
        contract.finalizeDebit.staticCall(debit, sig(predecessor),
          sig(successor), auth[0], auth[0]), "authorization");
      const otherChannel = [...debit]; otherChannel[0] = randomBytes(32);
      assert.notEqual(await contract.authorizationDigest(otherChannel),
        await contract.authorizationDigest(debit));
      pass(scenario, "authorization digest binds channel identity");
      const wrongTransition = [...debit]; wrongTransition[4] = debitAmount + 1n;
      await rejected(scenario, "signed wrong debit delta rejected",
        contract.finalizeDebit.staticCall(wrongTransition, sig(predecessor),
          sig(successor), ...await authorize(wrongTransition)), "debit transition");
      const badPredecessorSig = sig(predecessor); badPredecessorSig[0] = point(c.B);
      await rejected(scenario, "invalid predecessor BN254 signature rejected",
        contract.finalizeDebit.staticCall(debit, badPredecessorSig, sig(successor), ...auth), "pairing");
      const badSuccessorSig = sig(successor); badSuccessorSig[0] = point(c.B);
      await rejected(scenario, "invalid successor BN254 signature rejected",
        contract.finalizeDebit.staticCall(debit, sig(predecessor), badSuccessorSig, ...auth), "pairing");
      await tx(contract.connect(stranger).finalizeDebit(...finalizeArgs));
      assert.equal(await contract.finalVersion(id), nextVersion);
      pass(scenario, "both signatures authorize a nonzero final debit version");
      await rejected(scenario, "duplicate payment finalization rejected",
        contract.finalizeDebit.staticCall(...finalizeArgs), "payment replay");
      const stale = [...debit]; stale[1] = randomBytes(32);
      await rejected(scenario, "stale predecessor version rejected",
        contract.finalizeDebit.staticCall(stale, sig(predecessor),
          sig(successor), ...await authorize(stale)), "debit version");
      state = successor;
      value -= debitAmount;
      version = nextVersion;
      history.push({ operation: "debit", amount: Number(debitAmount),
        balance: Number(value), version: Number(version) });
      receive(9n); // 80 -> 89, retains nonzero final debit version 3.
      fresh();
      assert.equal(value, 89n);
      const claimArgs = [id, value, version, opening, point(state[0]), sig(state)];
      pass(scenario, "one blinded balance receives, spends, and receives again");
      await rejected(scenario, "close outside the close slot rejected",
        contract.request.staticCall(id), "slot");
      await tick(base + 510);
      await rejected(scenario, "outsider cannot initiate close",
        contract.connect(stranger).request.staticCall(id), "close");
      await tx((initiator === "user" ? contract : contract.connect(relay)).request(id));
      pass(scenario, "selected participant initiates close");
      await rejected(scenario, "new debit forbidden after close request",
        contract.finalizeDebit.staticCall(...finalizeArgs), "active before close");
      await rejected(scenario, "old signed receive state cannot override final debit version",
        contract.claim.staticCall(id, oldValue, 0n, oldOpening,
          point(oldState[0]), sig(oldState)), "range/version");
      const incorrectVersion = [...claimArgs]; incorrectVersion[2] = version + 1n;
      await rejected(scenario, "unfinalized version rejected",
        contract.claim.staticCall(...incorrectVersion), "range/version");
      const incorrectBalance = [...claimArgs]; incorrectBalance[1] = value + 1n;
      await rejected(scenario, "wrong closing balance rejected",
        contract.claim.staticCall(...incorrectBalance), "opening");
      const incorrectOpening = [...claimArgs]; incorrectOpening[3] = c.mod(opening + 1n);
      await rejected(scenario, "wrong commitment opening rejected",
        contract.claim.staticCall(...incorrectOpening), "opening");
      const incorrectSig = [...claimArgs]; incorrectSig[5] = sig(state);
      incorrectSig[5][0] = point(c.B);
      await rejected(scenario, "wrong closing BN254 signature rejected",
        contract.claim.staticCall(...incorrectSig), "pairing");
      await rejected(scenario, "relay cannot replace the user's claim",
        contract.connect(relay).claim.staticCall(...claimArgs), "claim");
      await tick(base + 1110);
      await tx(contract.claim(...claimArgs));
      pass(scenario, "BN254 pairing and versioned commitment opening accepted on EVM");
      await rejected(scenario, "duplicate claim rejected",
        contract.claim.staticCall(...claimArgs), "claim");
      await rejected(scenario, "payout before closing window rejected",
        contract.settle.staticCall(id), "window");
      await tick(base + 1711);
      const userBefore = await balance(userAddr), relayBefore = await balance(relayAddr);
      // A third party submits settlement, keeping participant payout accounting exact.
      await tx(contract.connect(stranger).settle(id));
      assert.equal(await balance(userAddr) - userBefore, 89n);
      assert.equal(await balance(relayAddr) - relayBefore, 166n);
      assert.equal(await balance(addr), 0n);
      pass(scenario, "exact complementary payouts conserve all 255 funded wei");
      await rejected(scenario, "duplicate payout rejected",
        contract.settle.staticCall(id), "window");
      scenarios.push({ initiator, history, final_debit_version: Number(version),
        user_payout_wei: 89, relay_payout_wei: 166, funded_wei: 255 });
    }
    const sourceHashes = Object.fromEntries([...sourceNames, "check-versioned-settlement.cjs"].map((name) => [name,
      createHash("sha256").update(fs.readFileSync(path.join(__dirname, name))).digest("hex")]));
    const result = {
      validation: "versioned-settlement-component", passed: true,
      generated_at: new Date().toISOString(),
      environment: { node: process.version, solc: solc.version(),
        ganache: require("ganache/package.json").version, evm: "Shanghai",
        chain_id: 1337, optimizer_runs: 200, via_ir: true },
      source_sha256: sourceHashes,
      scope: "Local EVM component evidence; no network or performance measurements.",
      assumptions_and_exclusions: [
        "Debits are cooperatively finalized with both participant ECDSA authorizations before close; no pending payment exists at close.",
        "Retains legacy six-slot close gating and does not validate revised arbitrary-time closing.",
        "A signing participant checks BP++ debit range proofs off chain; the EVM harness verifies state signatures and commitment differences, not BP++ proofs.",
        "Credit updates are authenticated BN254 state transitions constructed locally; the harness does not verify multi-hop release or Cash evidence.",
        "This does not implement admission, channel-status certification, multi-hop evidence recovery, or adversarial concurrent close with pending payments.",
        "Existing ReceivingChannel.sol and receiving-gas.cjs remain the receiving-only version-zero benchmark; these checks do not change Table 2 data.",
      ],
      scenarios, check_count: checks.length, checks,
    };
    fs.mkdirSync(path.dirname(output), { recursive: true });
    fs.writeFileSync(output, JSON.stringify(result, null, 2) + "\n");
    console.log(JSON.stringify({ passed: true, scenarios: scenarios.length,
      checks: checks.length, result: path.basename(output) }));
  } finally {
    await engine.disconnect();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
