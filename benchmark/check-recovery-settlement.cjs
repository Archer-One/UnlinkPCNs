"use strict";

// One local native-crypto/Ganache execution per scenario. These receipts are
// EVM gas observations, not Tor measurements or wall-clock latency samples.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const ganache = require("ganache");
const solc = require("solc");
const { BrowserProvider, ContractFactory, keccak256, ZeroHash } = require("ethers");
const c = require("./crypto.cjs");
const u = require("./unlink-network.cjs");
const { hex, uint64, point, stateSignature, sha256, nativeFixture,
  NativeCapture, TransactionLog } = require("./recovery-fixture.cjs");

const output = path.resolve(process.argv[2] ||
  path.join(__dirname, "..", "evaluation", "recovery_20261201"));
const sourceNames = ["RecoverySettlementHarness.sol", "check-recovery-settlement.cjs",
  "recovery-fixture.cjs", "crypto.cjs", "crypto-or.cjs", "unlink-network.cjs", "schedule.cjs"];
const sourceHashes = Object.fromEntries(sourceNames.map(name =>
  ["benchmark/" + name, sha256(fs.readFileSync(path.join(__dirname, name)))]));
const nativeHash = sha256(fs.readFileSync(path.join(__dirname, "native.node")));
const contractName = "RecoverySettlementHarness";
const built = JSON.parse(solc.compile(JSON.stringify({ language: "Solidity",
  sources: { [contractName + ".sol"]: {
    content: fs.readFileSync(path.join(__dirname, contractName + ".sol"), "utf8") } },
  settings: { optimizer: { enabled: true, runs: 200 }, viaIR: true, evmVersion: "shanghai",
    outputSelection: { "*": { "*": ["abi", "evm.bytecode.object", "evm.deployedBytecode.object"] } } },
})));
assert.deepEqual((built.errors || []).filter(e => e.severity === "error"), []);
const artifact = built.contracts[contractName + ".sol"][contractName];
const environment = { node: process.version, solc: solc.version(),
  ganache: require("ganache/package.json").version, ethers: require("ethers").version,
  evm: "Shanghai", chain_id: 1337, optimizer_runs: 200, via_ir: true,
  native_binary_sha256: nativeHash, local_clock: "explicit evm_setTime; block.timestamp in seconds" };
const scope = [
  "Local EVM integration of the existing native BP++/BN254/ECDSA payment path with an explicit adjudication adapter; no Tor transport or network timing is measured.",
  "Each primary scenario uses three relays, two public relay channels, two blinded user channels, one pending payment and one registered debit attempt, executed once. Independent auxiliary scenarios cover late joint evidence, funded receive-then-spend, and an expired downstream edge.",
  "The adapter publishes the route, receiving channel and native evidence; its gas costs describe this adapter, not an anonymous deployed settlement implementation or ordinary off-chain payment cost.",
  "BP++ proofs are verified natively off chain; private admission and network transport are outside this experiment. EVM verifies original native authorizations, release suffixes, state signatures, commitment transitions and closing openings.",
  "Unix initiation milliseconds are carried in native epochIndex; deterministic local block times test ordering and deadlines without measuring inclusion guarantees or real network recovery latency.",
  "Ephemeral Ganache account keys and commitment openings remain in memory; raw receipts contain public transaction logs, not private witnesses.",
  "The global edge-obligation reuse guard has been inspected statically; cross-source reuse is not separately exercised. Dynamic replay negatives cover the same registered payment, edge, final, Cash, claim and payout.",
];

(async () => {
  const engine = ganache.provider({ logging: { quiet: true },
    chain: { chainId: 1337, hardfork: "shanghai" }, wallet: { deterministic: true },
    miner: { timestampIncrement: 0 } });
  const log = new TransactionLog(output, engine);
  const checks = [], scenarios = [];
  const pass = (scenario, check) => {
    const record = { type: "assertion", scenario, check, passed: true };
    checks.push(record); log.write(record);
  };
  log.write({ type: "configuration", schema: "unlinkpcn-recovery-evm-v1",
    generated_at: new Date().toISOString(), environment, source_sha256: sourceHashes,
    scope, relays: 3, amount_wei: 3, channel_capacity_wei: 255,
    time_bounds_ms: { lifetime: u.T.expiryBound, synchronization: u.T.syncBound,
      inclusion: u.T.inclusion, response: u.T.response } });
  try {
    const provider = new BrowserProvider(engine); provider.pollingInterval = 10;
    const signers = await Promise.all(Array.from({ length: 7 }, (_, i) => provider.getSigner(i)));
    const addresses = await Promise.all(signers.map(s => s.getAddress()));
    const initialAccounts = engine.getInitialAccounts();
    const accounts = addresses.map(address => ({ address,
      secretKey: initialAccounts[address.toLowerCase()].secretKey }));
    const tick = async seconds => {
      await engine.request({ method: "evm_setTime", params: [seconds * 1000] });
      await engine.request({ method: "evm_mine", params: [] });
    };
    const balance = async address => BigInt(await engine.request({ method: "eth_getBalance",
      params: [address, "latest"] }));
    const contract = await new ContractFactory(artifact.abi, artifact.evm.bytecode.object, signers[6])
      .deploy(point(c.D), point(c.R), point(c.V), point(c.G), u.T.expiryBound,
        u.T.syncBound, u.T.inclusion, u.T.response, { gasLimit: 15000000 });
    await log.receipt("shared", "deploy", contract.deploymentTransaction(), 1,
      { stage: "deployment", purpose: "deployment" });
    await contract.waitForDeployment();
    const contractAddress = await contract.getAddress();
    const runtimeCode = Buffer.from((await engine.request({ method: "eth_getCode",
      params: [contractAddress, "latest"] })).slice(2), "hex");
    assert(runtimeCode.length > 0 && runtimeCode.length <= 24576, "runtime obeys EIP-170 code-size limit");

    for (const [scenarioIndex, plan] of [
      { id: "user-close-recovery", initiator: "user", recovery: true },
      { id: "relay-close-recovery", initiator: "relay", recovery: true },
      { id: "user-close-timeout", initiator: "user", recovery: false },
      { id: "relay-close-timeout", initiator: "relay", recovery: false },
      { id: "late-cooperative-final", initiator: "user", recovery: true, lateFinal: true, auxiliary: true },
      { id: "receive-then-spend-close", initiator: "relay", recovery: true, preReceive: true, auxiliary: true },
      { id: "expired-downstream-honest-upstream-recovery", initiator: "relay", recovery: true, adversarial: true, auxiliary: true },
    ].entries()) {
      const id = plan.id, base = 1800000000 + scenarioIndex * 3600;
      const f = nativeFixture(accounts), target = f.candidates[0];
      let oldPayer = { ...f.payer };
      const channels = [
        { name: "payer", id: hex(f.payer.cid), user: 0, relay: 1, blind: true,
          left: 127n, right: 128n, key: f.pub[0], state: f.payer.state },
        ...f.edges.map((edge, i) => ({ name: "edge-" + (i + 1), id: hex(edge.id),
          user: i + 1, relay: i + 2, blind: false, left: 127n, right: 128n,
          key: c.G, state: f.payer.state })),
        { name: "payee", id: hex(target.cid), user: 4, relay: 3, blind: true,
          left: 85n, right: 170n, key: f.pub[2], state: target.state },
      ];
      const send = async (operation, stage, method, args, actor = 6, purpose = "measurement") =>
        log.receipt(id, operation, await contract.connect(signers[actor])[method](...args,
          { gasLimit: 15000000 }), 1, { stage, purpose });
      const reject = async (operation, method, args, reason, actor = 6) => {
        await assert.rejects(contract.connect(signers[actor])[method].staticCall(...args), error => {
          if (reason) assert.equal(error.reason, reason, operation + " revert reason");
          return true;
        });
        await log.receipt(id, operation, await contract.connect(signers[actor])[method](...args,
          { gasLimit: 15000000 }), 0, { stage: "negative", purpose: "validation",
          expected_revert_reason: reason || null });
        pass(id, operation);
      };
      const claimArgs = state => [hex(state.cid), state.v, state.ver, state.r,
        point(state.state[0]), stateSignature(state.state)];
      await tick(base - (plan.preReceive ? 101 : 1));
      for (const channel of channels) {
        const txn = await contract.connect(signers[channel.user]).open(channel.id,
          addresses[channel.relay], channel.right, (base + 1) * 1000, point(channel.key),
          keccak256(c.stateWire(channel.state)), channel.blind,
          { value: channel.left, gasLimit: 15000000 });
        await log.receipt(id, "open-" + channel.name, txn, 1,
          { stage: "funding", purpose: "measurement" });
        const activation = await contract.connect(signers[channel.relay]).activate(channel.id,
          await contract.approval(channel.id), { value: channel.right, gasLimit: 15000000 });
        await log.receipt(id, "activate-" + channel.name, activation, 1,
          { stage: "funding", purpose: "measurement" });
      }
      assert.equal(await balance(contractAddress), 1020n);
      pass(id, "four bilaterally activated channels escrow exactly 1020 wei");
      let prefixPayout = null;
      if (plan.preReceive) {
        // A separately funded payer really pays into the main payer channel.
        // Its one-relay route shares the main first relay's issuer key.
        const pre = nativeFixture([accounts[5], accounts[1], accounts[0], accounts[4]], 1);
        pre.ys = [f.ys[0]]; pre.pub = [f.pub[0]];
        pre.payer.state = c.signState(c.commit(pre.payer.v, pre.payer.d, 0n, pre.payer.r), pre.ys[0]);
        pre.candidates[0] = f.payer;
        const extraId = hex(pre.payer.cid);
        let transaction = await contract.connect(signers[5]).open(extraId, addresses[1], 128n,
          (base - 99) * 1000, point(pre.pub[0]), keccak256(c.stateWire(pre.payer.state)), true,
          { value: 127n, gasLimit: 15000000 });
        await log.receipt(id, "prefix-open", transaction, 1, { stage: "prefix_funding", purpose: "measurement" });
        transaction = await contract.connect(signers[1]).activate(extraId, await contract.approval(extraId),
          { value: 128n, gasLimit: 15000000 });
        await log.receipt(id, "prefix-activate", transaction, 1, { stage: "prefix_funding", purpose: "measurement" });
        assert.equal(await balance(contractAddress), 1275n);
        await tick(base - 100);
        const beforeReceiveVersion = f.payer.ver;
        const prefixCapture = new NativeCapture(pre);
        let prefixId;
        await u.payment(pre, { transport: prefixCapture, epochIndex: (base - 100) * 1000,
          lifecycleCheck: async phase => {
            if (phase !== "authorize-credit") return;
            const L = prefixCapture.payerLock(); prefixId = keccak256(L.lock);
            const prepDeadline = L.epoch + L.preparationCutoff;
            const digest = await contract.prepareDigest(hex(f.payer.cid), prefixId, prepDeadline);
            await send("prefix-register-payment", "prefix_registration", "registerPayment", [hex(L.lock),
              hex(L.payerSignature), hex(L.relaySignature), hex(f.payer.cid), prepDeadline,
              pre.users[2].key.sign(digest).serialized, pre.users[1].key.sign(digest).serialized]);
            await tick(base - 94);
          },
          exercise: async (_signedLock, message, suffix) => {
            prefixCapture.release(message, suffix, 1);
            await send("prefix-exercise-payer", "prefix_recovery", "exercisePayer",
              [prefixId, hex(message), suffix.map(hex)]);
            await send("prefix-sync-payer", "prefix_synchronization", "syncPayer", [prefixId], 5);
            await send("prefix-cash-main-payer", "prefix_cash", "cash", [prefixId], 0);
            const recovered = await contract.recoverPayer(prefixId);
            return { message: Buffer.from(recovered.message.slice(2), "hex"),
              suffix: recovered.suffix.map(s => Buffer.from(s.slice(2), "hex")) };
          },
        });
        assert.equal(f.payer.v, 130n); assert.equal(f.payer.ver, beforeReceiveVersion);
        assert.equal((await contract.channelInfo(hex(f.payer.cid))).status, 2n);
        assert.equal((await contract.paymentInfo(prefixId)).cashed, true);
        pass(id, "funded native one-relay payment credits main payer 127 to 130 at unchanged debit version zero");
        await tick(base - 44);
        await send("prefix-current-claim", "prefix_claim", "claim", claimArgs(pre.payer), 5);
        const prefixInfo = await contract.channelInfo(extraId);
        prefixPayout = { channel: "prefix-payer", channel_id: extraId, kind: "blind",
          user: addresses[5], relay: addresses[1], funded_wei: 255, user_payout_wei: 124,
          relay_payout_wei: 131, selected_version: 1, allocated_attempt: 1,
          close_at_ms: Number(prefixInfo.closeAt), drain_at_ms: Number(prefixInfo.drainAt),
          response_deadline_ms: Number(prefixInfo.responseDeadline), payment_id: prefixId };
        oldPayer = { ...f.payer };
      }
      await tick(base);
      let capture, lock, payId, jointFinal, closing = false;
      const paymentArgs = async captured => {
        const L = captured.payerLock(), paymentId = keccak256(L.lock);
        const prep = L.epoch + L.preparationCutoff;
        const digest = await contract.prepareDigest(hex(target.cid), paymentId, prep);
        return { L, paymentId, args: [hex(L.lock), hex(L.payerSignature), hex(L.relaySignature),
          hex(target.cid), prep, f.users[4].key.sign(digest).serialized,
          f.users[3].key.sign(digest).serialized] };
      };
      const register = async () => {
        if (lock) return;
        const prepared = await paymentArgs(capture); lock = prepared.L; payId = prepared.paymentId;
        await send("register-payment", "registration", "registerPayment", prepared.args);
        pass(id, "original native payer signatures, BP++ proof and debit transition verified");
        await reject("replayed native lock rejected", "registerPayment", prepared.args, "payment replay");
      };
      const closePending = async () => {
        await tick(base + 5);
        const before = await contract.paymentInfo(payId);
        for (const channel of channels) {
          const state = await contract.channelInfo(channel.id);
          assert.equal(state.pending, payId);
          const actor = plan.initiator === "user" ? channel.user : channel.relay;
          await send("close-" + channel.name, "close", "requestClose", [channel.id], actor);
          const after = await contract.channelInfo(channel.id);
          assert.equal(after.status, 3n); assert.equal(after.closeAt, BigInt(base + 5) * 1000n);
          assert.equal(after.closeInitiator.toLowerCase(), addresses[actor].toLowerCase());
        }
        const after = await contract.paymentInfo(payId);
        assert.equal(after.releaseDeadline, before.releaseDeadline);
        assert.equal(after.prepDeadline, before.prepDeadline);
        pass(id, "participant close during pending payment retains original release and preparation horizons");
        await send("repeat-close-does-not-reset", "validation", "requestClose", [channels[0].id],
          plan.initiator === "user" ? 0 : 1, "validation");
        assert.equal((await contract.channelInfo(channels[0].id)).closeAt, BigInt(base + 5) * 1000n);
        pass(id, "repeated close cannot restart response window");
        await reject("payout before response deadline rejected", "settle", [channels[0].id], "settlement window");
        await reject("pending claim rejected", "claim", claimArgs(oldPayer), "claim window/pending", 0);
        closing = true;
      };
      capture = new NativeCapture(f, async ({ phase }) => {
        if (plan.lateFinal && phase === "cash") throw Error("WITHHELD_NATIVE_CASH");
      });
      const publicChannel = {
        reserve: async (index, obligation, leftSig, rightSig) => {
          await register();
          await send("register-edge-" + index, "registration", "registerEdge",
            [payId, index, hex(obligation), hex(leftSig), hex(rightSig)]);
        },
        exercise: async (index, message, suffix) => {
          capture.release(message, suffix, index + 1);
          if (plan.adversarial && index === 2) {
            // The two colluding downstream relays sign a valid suffix after
            // their own edge has expired. No transfer on that edge is invented.
            const edge = await contract.edgeInfo(payId, index);
            assert.equal(edge.expired, true); assert.equal(edge.satisfied, false);
            await reject("expired downstream edge rejects otherwise valid suffix", "exerciseEdge",
              [payId, index, hex(message), suffix.map(hex)], "edge resolved");
            pass(id, "colluding downstream relays supply native suffix without downstream settlement");
            return { message, suffix };
          }
          if (index === 2) {
            await reject("truncated release suffix rejected", "exerciseEdge",
              [payId, index, hex(message), []], "release suffix");
            const wrong = Buffer.from(suffix[0]); wrong[3] ^= 1;
            await reject("invalid release signature rejected", "exerciseEdge",
              [payId, index, hex(message), [hex(wrong)]], "release signature");
            const wrongCredit = c.signState(c.change(lock.recipientPredecessor[0], lock.amount + 1n, 0n), f.ys[2]);
            const wrongMessage = c.pack(lock.context, c.stateWire(wrongCredit));
            await reject("validly signed wrong terminal credit rejected", "exerciseEdge",
              [payId, index, hex(wrongMessage), [hex(c.sign(f.users[3], "release", wrongMessage))]], "terminal transition");
          }
          await send("exercise-edge-" + index, "edge_recovery", "exerciseEdge",
            [payId, index, hex(message), suffix.map(hex)]);
          const recovered = await contract.recoverEdge(payId, index);
          assert.equal(recovered.message, hex(message));
          assert.deepEqual([...recovered.suffix], suffix.map(hex));
          await reject("edge-" + index + " replay cannot transfer twice", "exerciseEdge",
            [payId, index, hex(message), suffix.map(hex)], "edge resolved");
          pass(id, "edge-" + index + " cached native suffix recovered from EVM and verified upstream");
          return { message: Buffer.from(recovered.message.slice(2), "hex"),
            suffix: recovered.suffix.map(s => Buffer.from(s.slice(2), "hex")) };
        },
      };
      let nativeResult;
      const options = { transport: capture, epochIndex: base * 1000, publicChannel,
        lifecycleCheck: async phase => {
          if (phase === "authorize-credit") {
            await closePending();
            if (!plan.recovery) throw Error("WITHHELD_NATIVE_RELEASE");
            await tick(base + (plan.adversarial ? 12 : 6));
            if (plan.adversarial) await send("expire-colluding-downstream-edge", "expiry", "expireEdge", [payId, 2]);
          }
        },
      };
      if (plan.lateFinal) options.onFinalized = async evidence => { jointFinal = evidence; };
      else if (plan.recovery) options.exercise = async (signedLock, message, suffix) => {
        capture.release(message, suffix, 1);
        await send("exercise-payer", "payer_recovery", "exercisePayer", [payId, hex(message), suffix.map(hex)]);
        const recovered = await contract.recoverPayer(payId);
        assert.equal(recovered.message, hex(message));
        assert.deepEqual([...recovered.suffix], suffix.map(hex));
        await send("sync-payer", "synchronization", "syncPayer", [payId], 0);
        await send("cash", "cash", "cash", [payId], 4);
        const fin = c.pack(c.digest(signedLock.lock), uint64(lock.attempt), message, c.pack(...suffix));
        await reject("cooperative final after unilateral evidence cannot debit twice", "submitFinal",
          [payId, hex(message), suffix.map(hex), hex(c.sign(f.users[0], "final", fin)),
            hex(c.sign(f.users[1], "final", fin))], "payer resolved");
        await reject("duplicate Cash cannot credit twice", "cash", [payId], "cash", 4);
        assert.equal(await contract.finalVersion(hex(f.payer.cid)), 1n);
        pass(id, "withheld payer final signature recovered via EVM; complete native Cash evidence returned");
        return { message: Buffer.from(recovered.message.slice(2), "hex"),
          suffix: recovered.suffix.map(s => Buffer.from(s.slice(2), "hex")) };
      };
      try { nativeResult = await u.payment(f, options); }
      catch (error) {
        const expected = plan.lateFinal ? "WITHHELD_NATIVE_CASH" : "WITHHELD_NATIVE_RELEASE";
        if (plan.recovery && !plan.lateFinal) throw error;
        assert.equal(error.message, expected); pass(id, expected);
      }
      assert(closing && lock && payId);
      if (!plan.recovery || plan.lateFinal) {
        await tick(base + 33);
        if (plan.lateFinal) {
          await reject("late unilateral evidence rejected before expiry cleanup", "exercisePayer",
            [payId, hex(jointFinal.message), jointFinal.suffix.map(hex)], "late payer evidence");
        }
        await send("expire-payer", "expiry", "expirePayer", [payId]);
        if (!plan.recovery) for (const index of [1, 2])
          await send("expire-edge-" + index, "expiry", "expireEdge", [payId, index]);
        await send("expire-preparation", "expiry", "expirePreparation", [payId]);
        f.pending = null; delete target.pending;
        for (const edge of f.edges) delete edge.pending;
        assert.equal(await contract.finalVersion(hex(f.payer.cid)), 0n);
        pass(id, "expired pending reservations clear without finalizing a debit or accepting Cash");
      }
      if (!plan.recovery) {
        assert.equal(f.payer.v, 127n); assert.equal(target.v, 85n);
        assert.equal(f.payer.ver, 0n); assert.equal(f.h, 1n);
        pass(id, "native withheld-release path preserves balances and consumes attempt label only");
      } else if (!plan.lateFinal) {
        assert(nativeResult && nativeResult.frames > 0);
        assert.equal(f.payer.v, plan.preReceive ? 127n : 124n); assert.equal(target.v, 88n); assert.equal(f.payer.ver, 1n);
        pass(id, "complete original native payment accepts recovered evidence and reaches conserved balances");
      }
      if (plan.adversarial) {
        // Only the colluding adapter's local edge ledger was allowed to pretend
        // success; final accounting is taken from its unchanged EVM balances.
        const edge = await contract.channelInfo(channels[2].id);
        assert.equal(edge.leftBalance, 127n); assert.equal(edge.rightBalance, 128n);
        f.edges[1].left = edge.leftBalance; f.edges[1].right = edge.rightBalance;
        assert.equal(await contract.finalVersion(hex(f.payer.cid)), 1n);
        assert.equal((await contract.edgeInfo(payId, 1)).satisfied, true);
        pass(id, "honest first relay recovers payer funds despite expired downstream edge and timely valid prefix evidence");
      }

      await tick(base + 50);
      if (plan.lateFinal) {
        await send("claim-old-version-before-late-final", "claim", "claim", claimArgs(oldPayer), 0);
        await tick(base + 51);
        await send("late-joint-final", "payer_recovery", "submitFinal", [payId,
          hex(jointFinal.message), jointFinal.suffix.map(hex), hex(jointFinal.userFinal), hex(jointFinal.relayFinal)]);
        await send("sync-late-joint-final", "synchronization", "syncPayer", [payId], 0);
        assert.equal(await contract.finalVersion(hex(f.payer.cid)), 1n);
        pass(id, "genuine jointly signed native final admitted after payment cutoff within close response");
        await reject("expired preparation rejects late Cash", "cash", [payId], "cash", 4);
      } else if (plan.recovery) {
        await reject("old signed version cannot replace finalized debit", "claim", claimArgs(oldPayer), "claim version/range", 0);
      }
      const currentArgs = claimArgs(f.payer), wrongBalance = [...currentArgs]; wrongBalance[1] += 1n;
      await reject("wrong closing opening rejected", "claim", wrongBalance, "opening", 0);
      await reject("relay cannot submit user opening", "claim", currentArgs, "claim window/pending", 1);
      await send("claim-current-payer-version", "claim", "claim", currentArgs, 0);
      await send("claim-payee", "claim", "claim", claimArgs(target), 4);
      await reject("same version claim cannot replace first opening", "claim", currentArgs, "claim version/range", 0);
      if (plan.lateFinal) pass(id, "early version-zero claim does not block later finalized version-one claim");

      // A fresh, fully native signed attempt is generated after close solely as
      // rejected test evidence. expireLock does not alter accepted wallet balances.
      const freshCapture = new NativeCapture(f);
      await u.payment(f, { transport: freshCapture, epochIndex: (base + 51) * 1000, expireLock: true });
      await tick(base + 52);
      const fresh = await paymentArgs(freshCapture);
      await reject("fresh native session initiated after close rejected", "registerPayment", fresh.args,
        "post-close origin/window");
      assert.equal((await contract.channelInfo(hex(f.payer.cid))).allocated, 1n);
      pass(id, "post-close rejection cannot allocate another attempt or change finalized version");

      const expectedLeft = [f.payer.v, ...f.edges.map(e => e.left), target.v];
      const payouts = [];
      await tick(base + 108);
      if (prefixPayout) {
        const leftBefore = await balance(addresses[5]), rightBefore = await balance(addresses[1]);
        await send("prefix-settle", "prefix_payout", "settle", [prefixPayout.channel_id]);
        assert.equal(await balance(addresses[5]) - leftBefore, 124n);
        assert.equal(await balance(addresses[1]) - rightBefore, 131n);
        payouts.push(prefixPayout);
      }
      for (const [index, channel] of channels.entries()) {
        const before = await contract.channelInfo(channel.id);
        assert.equal(before.pending, ZeroHash);
        assert.equal(before.closeAt, BigInt(base + 5) * 1000n);
        const leftBefore = await balance(addresses[channel.user]);
        const rightBefore = await balance(addresses[channel.relay]);
        await send("settle-" + channel.name, "payout", "settle", [channel.id]);
        const left = await balance(addresses[channel.user]) - leftBefore;
        const right = await balance(addresses[channel.relay]) - rightBefore;
        assert.equal(left, expectedLeft[index]); assert.equal(left + right, 255n);
        assert.equal((await contract.channelInfo(channel.id)).status, 4n);
        payouts.push({ channel: channel.name, channel_id: channel.id, kind: channel.blind ? "blind" : "public",
          user: addresses[channel.user], relay: addresses[channel.relay], funded_wei: 255,
          user_payout_wei: Number(left), relay_payout_wei: Number(right),
          selected_version: Number(before.version), allocated_attempt: Number(before.allocated),
          close_at_ms: Number(before.closeAt), drain_at_ms: Number(before.drainAt),
          response_deadline_ms: Number(before.responseDeadline) });
      }
      assert.equal(await balance(contractAddress), 0n);
      await reject("retired channel cannot pay twice", "settle", [channels[0].id], "settlement window");
      pass(id, "actual EVM payouts conserve every funded wei and select the highest finalized debit version");
      const actorAccounting = addresses.slice(0, 6).map((address, index) => ({
        role: ["main-payer", "relay-1", "relay-2", "relay-3", "payee", "prefix-payer"][index],
        address, funded_wei: 0, payout_wei: 0, net_wei: 0,
      }));
      for (const payout of payouts) {
        const left = actorAccounting.find(actor => actor.address === payout.user);
        const right = actorAccounting.find(actor => actor.address === payout.relay);
        const initialLeft = payout.channel === "payee" ? 85 : 127;
        left.funded_wei += initialLeft; right.funded_wei += 255 - initialLeft;
        left.payout_wei += payout.user_payout_wei; right.payout_wei += payout.relay_payout_wei;
      }
      for (const actor of actorAccounting) actor.net_wei = actor.payout_wei - actor.funded_wei;
      const expectedNets = !plan.recovery ? [0, 0, 0, 0, 0, 0] : plan.lateFinal ? [-3, 0, 0, 3, 0, 0] :
        plan.preReceive ? [0, 0, 0, 0, 3, -3] : plan.adversarial ? [-3, 0, 3, -3, 3, 0] : [-3, 0, 0, 0, 3, 0];
      assert.deepEqual(actorAccounting.map(actor => actor.net_wei), expectedNets);
      pass(id, "participant payouts match intended value flow and honest forwarding relays lose no collateral");
      const finalPayment = await contract.paymentInfo(payId);
      scenarios.push({ id, category: plan.auxiliary ? "auxiliary" : "primary", samples: 1,
        close_initiator: plan.initiator, branch: plan.lateFinal ? "late-cooperative-final" :
          plan.preReceive ? "funded-receive-then-spend" : plan.adversarial ? "expired-downstream-valid-suffix" :
          plan.recovery ? "unilateral-recovery" : "timeout", relays: 3, amount_wei: 3,
        payment_id: payId, native_range_proof_bytes: lock.rangeProof.length,
        native_frames: capture.counts, initiation_ms: base * 1000,
        original_release_deadline_ms: Number(finalPayment.releaseDeadline),
        original_preparation_deadline_ms: Number(finalPayment.prepDeadline),
        final_payment: { finalized: finalPayment.finalized, expired: finalPayment.expired,
          synced: finalPayment.synced, cashed: finalPayment.cashed, preparation_expired: finalPayment.prepExpired },
        channels: payouts, actor_accounting: actorAccounting,
        funded_wei: prefixPayout ? 1275 : 1020, paid_wei: payouts.reduce((sum, p) => sum + p.user_payout_wei + p.relay_payout_wei, 0),
        remaining_contract_escrow_wei: 0,
        passed_assertions: checks.filter(check => check.scenario === id).length });
      console.log(JSON.stringify({ scenario: id, passed: true, assertions: scenarios.at(-1).passed_assertions }));
    }
    // Bind final artifacts to the exact sources which produced the execution.
    for (const name of sourceNames) assert.equal(sha256(fs.readFileSync(path.join(__dirname, name))),
      sourceHashes["benchmark/" + name], "source changed during execution: " + name);
    log.write({ type: "complete", passed: true, scenarios: scenarios.length, assertions: checks.length });
    const rawHash = sha256(fs.readFileSync(log.filename));
    const transactions = log.records.filter(record => record.type === "transaction");
    const summary = { schema: "unlinkpcn-recovery-evm-v1", generated_at: new Date().toISOString(),
      raw_sha256: rawHash, source_sha256: sourceHashes, environment, scope,
      metric: "actual receipt gasUsed", unit: "gas", samples_per_scenario: 1,
      deployment_excluded: true,
      deployment_gas: transactions.filter(t => t.purpose === "deployment").reduce((s, t) => s + t.gas_used, 0),
      scenarios: scenarios.map(scenario => {
        const records = transactions.filter(t => t.scenario === scenario.id);
        const measured = records.filter(t => t.purpose === "measurement" && t.status === 1);
        const stages = {};
        for (const t of measured) stages[t.stage] = (stages[t.stage] || 0) + t.gas_used;
        return { id: scenario.id, category: scenario.category, samples: 1, stage_gas: stages,
          total_successful_measurement_gas: measured.reduce((s, t) => s + t.gas_used, 0),
          measurement_transactions: measured.length,
          validation_success_gas: records.filter(t => t.purpose === "validation" && t.status === 1).reduce((s, t) => s + t.gas_used, 0),
          reverted_gas: records.filter(t => t.status === 0).reduce((s, t) => s + t.gas_used, 0),
          reverted_transactions: records.filter(t => t.status === 0).length };
      }) };
    const validation = { schema: summary.schema, validation: "native-pending-close-recovery-EVM",
      passed: true, generated_at: summary.generated_at, raw_sha256: rawHash,
      source_sha256: sourceHashes, environment, scope, contract_address: contractAddress,
      runtime_bytecode_sha256: sha256(runtimeCode), runtime_code_bytes: runtimeCode.length,
      compiled_runtime_template_sha256: sha256(Buffer.from(artifact.evm.deployedBytecode.object, "hex")),
      scenarios, assertions: checks.map(({ type, ...check }) => check) };
    fs.writeFileSync(path.join(output, "summary.json"), JSON.stringify(summary, null, 2) + "\n");
    fs.writeFileSync(path.join(output, "validation.json"), JSON.stringify(validation, null, 2) + "\n");
    console.log(JSON.stringify({ validation: validation.validation, passed: true,
      scenarios: scenarios.length, assertions: checks.length, transactions: transactions.length }));
  } catch (error) {
    log.write({ type: "failure", name: error.name, message: error.shortMessage || error.message });
    throw error;
  } finally { await engine.disconnect(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
