'use strict';
const path = require('node:path');
const c = require('./crypto.cjs');
const u = require('./unlink-network.cjs');
const a = require('./amhl-ecdsa.cjs');
const {Transport} = require('./transport-tcp.cjs');
const k = Number(process.argv[2] || 2);
const mode = process.argv[3] || 'tor';
if(!['tor','tcp'].includes(mode)) throw Error('Expected tor or tcp');
if (![2,4,6,8,10,12].includes(k)) throw Error('Expected k in 2,4,6,8,10,12');
(async () => {
 const t = new Transport(mode, path.join(__dirname,'tor-server'));
 try {
  await t.ready;
  for (const protocol of ['unlink','amhl-ecdsa']) {
   await t.prepare(protocol,k); t.reset();
   const result = protocol === 'unlink' ? await u.payment(u.fixture(k,64),{transport:t,timetable:require('./timetable.cjs')}) : await a.payment(a.fixture(k),t);
   c.assert(result.elapsed_ms > 0);
   c.assert.equal(result.frames,t.trace.length);
   for(const m of t.trace)c.assert.equal(m.transport,mode==='tor'&&m.anonymous?'tor':'tcp');
   console.log(JSON.stringify({protocol,k,mode,anonymous_tor_messages:t.trace.filter(m=>m.transport==='tor').length,public_tcp_messages:t.trace.filter(m=>m.transport==='tcp').length,elapsed_ms:result.elapsed_ms,bytes:result.bytes,frames:result.frames}));
  }
 } finally { await t.close(); }
})().catch(e=>{ console.error(e);process.exitCode=1; });
