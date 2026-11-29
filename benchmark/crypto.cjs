'use strict';
const c=require('./crypto-or.cjs'),native=require('./native.node');
const originalProve=c.proveRange,originalVerify=c.verifyRange;
let scheme='bp++',metrics={};
function inputs(C,d,ver,x,cap,ctx){
 c.assert(x>0n&&x<=cap&&cap<1n<<64n);
 const A=C.subtract(c.mul(c.D,d)).subtract(c.mul(c.V,ver));
 const tag=c.digest(c.named('range',ctx,c.enc(C),c.bytes(d),c.bytes(ver),c.bytes(x),c.bytes(cap)));
 return {targets:[A.subtract(c.mul(c.B,x)),c.mul(c.B,cap).subtract(A)],scopes:[c.named('lower',tag),c.named('upper',tag)]};
}
function record(key,start){metrics[key]=(metrics[key]||0)+performance.now()-start;}
c.proveRange=function(h,C,x,ctx){const t=performance.now();try{
 let proof;if(scheme==='or')proof=originalProve(h,C,x,ctx);else{
  const {scopes}=inputs(C,h.d,h.ver,x,h.cap,ctx);
  c.assert(h.v>=x&&h.v<=h.cap);
  proof=c.pack(native.bpProve(c.bytes(h.v-x,8),c.bytes(c.mod(h.r)),c.enc(c.B),c.enc(c.R),scopes[0]),native.bpProve(c.bytes(h.cap-h.v,8),c.bytes(c.mod(-h.r)),c.enc(c.B),c.enc(c.R),scopes[1]));
 }metrics.proof_bytes=proof.length;return proof;
}finally{record('prove_ms',t)}};
c.verifyRange=function(C,d,ver,x,cap,ctx,proof){const t=performance.now();try{
 if(scheme==='or')return originalVerify(C,d,ver,x,cap,ctx,proof);
 const {targets,scopes}=inputs(C,d,ver,x,cap,ctx),parts=c.unpack(proof);c.assert.equal(parts.length,2);
 for(let i=0;i<2;i++)c.assert(native.bpVerify(c.enc(targets[i]),parts[i],c.enc(c.B),c.enc(c.R),scopes[i]),'BP++ range verification');
}finally{record('verify_ms',t)}};
c.setRangeScheme=function(s){c.assert(['or','bp++'].includes(s));scheme=s;};
c.resetRangeMetrics=()=>{metrics={};};c.rangeMetrics=()=>({...metrics});module.exports=c;
