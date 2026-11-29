'use strict';
const c=require('./crypto.cjs'),native=require('./native.node'),{randomBytes}=require('node:crypto');
const scope=Buffer.from('boundary tests'),cap=(1n<<64n)-1n;
for(const value of [0n,1n,15n,16n,cap/2n,cap]){
 const r=c.rand(),C=c.mul(c.B,value).add(c.mul(c.R,r));
 const p=native.bpProve(c.bytes(value,8),c.bytes(r),c.enc(c.B),c.enc(c.R),scope);
 c.assert(native.bpVerify(c.enc(C),p,c.enc(c.B),c.enc(c.R),scope));
 c.assert(!native.bpVerify(c.enc(C.add(c.B)),p,c.enc(c.B),c.enc(c.R),scope));
 c.assert(!native.bpVerify(c.enc(C),p,c.enc(c.B),c.enc(c.R),Buffer.from('other context')));
 for(const ix of [1,33,65,193,321,449,481,513]){const bad=Buffer.from(p);bad[ix]^=1;let rejected=false;try{rejected=!native.bpVerify(c.enc(C),bad,c.enc(c.B),c.enc(c.R),scope)}catch{rejected=true}c.assert(rejected);}
 c.assert.throws(()=>native.bpVerify(c.enc(C),p.subarray(1),c.enc(c.B),c.enc(c.R),scope));
 console.log('boundary accepted and binding mutations rejected',value.toString(),p.length);
}
const h={v:50n,d:5n,ver:9n,r:c.rand(),cap:100n},x=10n,C=c.commit(h.v,h.d,h.ver,h.r),ctx=randomBytes(32);
const proof=c.proveRange(h,C,x,ctx);c.verifyRange(C,h.d,h.ver,x,h.cap,ctx,proof);
for(const args of [[C,h.d+1n,h.ver,x,h.cap,ctx],[C,h.d,h.ver+1n,x,h.cap,ctx],[C,h.d,h.ver,x+1n,h.cap,ctx],[C,h.d,h.ver,x,h.cap+1n,ctx]])c.assert.throws(()=>c.verifyRange(...args,proof));
c.assert.throws(()=>c.proveRange({...h,v:9n},C,x,ctx));
c.assert.throws(()=>c.proveRange({...h,v:101n},C,x,ctx));
(async()=>{const u=require('./unlink-network.cjs'),f=u.fixture(3,64);for(let i=0;i<3;i++){c.resetRangeMetrics();const r=await u.payment(f);console.log('payment',r.elapsed_ms,c.rangeMetrics());}console.log('PASS')})().catch(e=>{console.error(e);process.exitCode=1;});
