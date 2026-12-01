"use strict";
const assert = require("node:assert/strict");

// Milliseconds from the first Setup dispatch. Open occupies [-1000,0).
const T = Object.freeze({
  maxRelays: 6,
  setup: 0,
  reply: 350,
  lock: 1750,
  candidate: 3000,
  payerLock: 3700,
  lockAck: 3950,
  link: 4050,
  release: 5350,
  lastRelaySend: 6000,
  reverseStep: 550,
  terminalWork: 450,
  final: 8750,
  counter: 9450,
  cashStart: 17500,
  cash: 18000,
  prep: 31000,
  close: 32000,
  nextOpen: 33000,
  epoch: 34000,
  terminalCut: 6500,
  spacing: 1750,
  grid: 250,
  gridOrigin: 5500,
  inclusion: 200,
  recoveryWork: 500,
  cooperativeGrace: 700,
  releaseBound: 1700,
  syncBound: 12750,
  anonymousBound: 900,
  expiryBound: 32000,
  response: 102000,
  tickTolerance: 25,
});
const releaseTick = (i, t = T) =>
  t.lastRelaySend + (t.maxRelays - i) * t.reverseStep;
const deadline = (i, t = T) => t.terminalCut + (t.maxRelays - i) * t.spacing;
function rescueTick(ready, t = T) {
  return (
    t.gridOrigin +
    Math.max(0, Math.ceil((ready - t.gridOrigin) / t.grid)) * t.grid
  );
}
function admit(k, t = T) {
  assert(Number.isInteger(k) && k >= 1 && k <= t.maxRelays, "route");
  assert(
    t.grid > 0 &&
      t.gridOrigin >= t.release &&
      t.gridOrigin - t.release <= t.grid,
    "rescue grid",
  );
  const ts = Array.from({ length: k + 1 }, (_, i) => deadline(i, t));
  assert(
    t.release <= releaseTick(k, t) - t.terminalWork &&
      t.final === releaseTick(1, t),
    "release rounds",
  );
  assert(
    t.link + (k - 2) * 210 + 90 < t.release &&
      t.final < t.counter &&
      t.counter < ts[1],
    "cooperative rounds",
  );
  assert(
    t.recoveryWork +
      t.cooperativeGrace +
      t.grid +
      t.inclusion +
      t.tickTolerance <=
      t.releaseBound,
    "reverse budget",
  );
  for (let i = k; i >= 1; i--) {
    assert(ts[i] + t.releaseBound < ts[i - 1], "deadline spacing");
    const lastReady =
      i === k
        ? releaseTick(k, t) + t.tickTolerance
        : ts[i + 1] + t.recoveryWork + t.cooperativeGrace;
    const dispatch = rescueTick(lastReady, t);
    assert(
      dispatch + t.tickTolerance + t.inclusion <= ts[i],
      "fallback inclusion",
    );
  }
  assert(
    ts[0] < t.cashStart && ts[0] + t.recoveryWork < t.cash,
    "same-epoch evidence",
  );
  assert(
    t.cashStart <= t.cash &&
      t.cash + t.tickTolerance - t.release <= t.syncBound,
    "Cash wait",
  );
  assert(
    ts[0] + t.syncBound + t.anonymousBound < t.prep &&
      t.cash + t.tickTolerance + t.anonymousBound < t.prep,
    "preparation bound",
  );
  assert(
    t.prep < t.close &&
      t.prep - t.setup <= t.expiryBound &&
      ts[0] - t.lock <= t.expiryBound,
    "admission lifetime",
  );
  assert(
    t.response % t.epoch === 0 &&
      t.response > t.expiryBound + t.syncBound + 2 * t.inclusion + t.epoch,
    "settlement window",
  );
  assert(
    t.close < t.nextOpen && t.nextOpen + t.inclusion <= t.epoch,
    "close notice before Setup",
  );
  return ts;
}
module.exports = { T, admit, releaseTick, rescueTick, deadline };
