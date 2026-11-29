"use strict";
const fs = require("node:fs"),
  path = require("node:path"),
  ganache = require("ganache"),
  solc = require("solc");
const { BrowserProvider, ContractFactory, keccak256 } = require("ethers");
const { randomBytes } = require("node:crypto"),
  c = require("./crypto.cjs");
const dir = process.argv[2] || "run-data";
fs.mkdirSync(dir, { recursive: true });
const output = path.join(dir, "gas.jsonl");
if (fs.existsSync(output)) throw Error("fresh gas output required");
const name = "ReceivingChannel.sol",
  src = fs.readFileSync(path.join(__dirname, name), "utf8");
const input = {
  language: "Solidity",
  sources: { [name]: { content: src } },
  settings: {
    optimizer: { enabled: true, runs: 200 },
    viaIR: true,
    evmVersion: "shanghai",
    outputSelection: { "*": { "*": ["abi", "evm.bytecode.object"] } },
  },
};
const built = JSON.parse(solc.compile(JSON.stringify(input)));
if (built.errors?.some((e) => e.severity === "error"))
  throw Error(JSON.stringify(built.errors));
const info = built.contracts[name].ReceivingChannel;
const point = (p) => {
  const { x, y } = p.toAffine();
  return typeof x === "bigint" ? [x, y] : [x.c1, x.c0, y.c1, y.c0];
};
(async () => {
  const engine = ganache.provider({
    logging: { quiet: true },
    chain: { chainId: 1337, hardfork: "shanghai" },
    wallet: { deterministic: true },
    miner: { timestampIncrement: 0 },
  });
  try {
    const provider = new BrowserProvider(engine);
    provider.pollingInterval = 20;
    const user = await provider.getSigner(0),
      relay = await provider.getSigner(1);
    const contract = await new ContractFactory(
      info.abi,
      info.evm.bytecode.object,
      user,
    ).deploy(point(c.D), point(c.R), point(c.G));
    await contract.waitForDeployment();
    const addr = await contract.getAddress(),
      relayAddr = await relay.getAddress(),
      userAddr = await user.getAddress();
    const rec = (row) => fs.appendFileSync(output, JSON.stringify(row) + "\n");
    rec({
      op: "deployment",
      gas: Number((await contract.deploymentTransaction().wait()).gasUsed),
      compiler: solc.version(),
      evm: "Ganache 7.9.2 Shanghai, optimizer 200 viaIR",
    });
    const tick = async (t) => {
      await engine.request({ method: "evm_setTime", params: [t * 1000] });
      await engine.request({ method: "evm_mine", params: [] });
    };
    const balance = async (who) =>
      BigInt(
        await engine.request({
          method: "eth_getBalance",
          params: [who, "latest"],
        }),
      );
    for (let batch = 0; batch < 10; batch++) {
      const who = batch % 2 ? "relay" : "user",
        id = randomBytes(32),
        y = c.rand(),
        Y = c.mul(c.G, y),
        opening = c.rand(),
        d = c.mod(c.num(c.digest(c.named("domain", id))));
      const base = 1800000000 + 3600 * batch,
        initial = c.signState(c.commit(85n, d, 0n, opening), y),
        old = c.refresh(initial);
      c.verifyState(old.state, Y);
      const signed = c.signState(c.change(old.state[0], 3n, 0n), y);
      c.verifyUpdate(old.state, signed, 3n, 0n, Y);
      const keep = c.refresh(signed),
        claim = c.refresh(keep.state),
        blind = c.mod(opening + old.delta + keep.delta + claim.delta);
      const record = async (op, tx) => {
        const receipt = await (await tx).wait();
        c.assert.equal(receipt.status, 1);
        rec({
          batch,
          initiator: who,
          op,
          gas: Number(receipt.gasUsed),
          block: receipt.blockNumber,
          tx_hash: receipt.hash,
        });
        return receipt;
      };
      await tick(base + 10);
      const hashed = keccak256(c.stateWire(initial));
      await record(
        "user_fund",
        contract.open(id, relayAddr, 170n, base + 95, point(Y), hashed, {
          value: 85n,
        }),
      );
      await record(
        "relay_fund_activate",
        contract
          .connect(relay)
          .activate(id, await contract.approval(id), { value: 170n }),
      );
      c.assert.equal(await balance(addr), 255n);
      const args = [
        id,
        88n,
        0n,
        blind,
        point(claim.state[0]),
        claim.state.slice(1).map(point),
      ];
      await c.assert.rejects(contract.request.staticCall(id));
      await tick(base + 510);
      await record(
        "close_request",
        (who === "relay" ? contract.connect(relay) : contract).request(id),
      );
      await c.assert.rejects(contract.connect(relay).claim.staticCall(...args));
      const bad = [...args];
      bad[1] = 89n;
      await c.assert.rejects(contract.claim.staticCall(...bad));
      const badSig = [...args];
      badSig[5] = [...args[5]];
      badSig[5][0] = point(c.B);
      await c.assert.rejects(contract.claim.staticCall(...badSig));
      await tick(base + 1110);
      await record("user_claim", contract.claim(...args));
      await c.assert.rejects(contract.settle.staticCall(id));
      await tick(base + 1711);
      const beforeRelay = await balance(relayAddr);
      const beforeUser = await balance(userAddr);
      const payout = await record("payout", contract.settle(id));
      c.assert.equal((await balance(userAddr)) - beforeUser + payout.fee, 88n);
      c.assert.equal(await balance(addr), 0n);
      c.assert.equal((await balance(relayAddr)) - beforeRelay, 167n);
      await c.assert.rejects(contract.settle.staticCall(id));
      console.log("gas", batch, who);
    }
  } finally {
    await engine.disconnect();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
