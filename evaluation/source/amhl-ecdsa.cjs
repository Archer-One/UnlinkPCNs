'use strict';
// Fig.5 of Malavolta et al., NDSS 2019. KGen is provisioned outside timers.
// The logical parties have separate key-share objects; no ordinary one-party
// ECDSA signing substitutes for the Paillier-based joint locking protocol.
const {randomBytes,generatePrimeSync,createHash}=require('node:crypto');
const {secp256k1:ec}=require('@noble/curves/secp256k1');
const {keccak256,getBytes,recoverAddress,computeAddress}=require('ethers');
const {assert,pack,unpack,bytes,num}=require('./crypto.cjs');
const native=require('./native.node');
const P=ec.ProjectivePoint,G=P.BASE,q=ec.CURVE.n;
const mod=x=>((x%q)+q)%q;
const u=x=>bytes(BigInt(x),8);
const bigintBytes=x=>{let h=x.toString(16);if(h.length%2)h='0'+h;return Buffer.from(h,'hex');};
const hash=(...parts)=>createHash('sha256').update(pack(...parts)).digest();
const point=p=>Buffer.from(p.toRawBytes(false)).subarray(1);
const read=b=>{assert.equal(b.length,64);const p=P.fromHex(Buffer.concat([Buffer.from([4]),b]));p.assertValidity();return p;};
const mul=(p,s)=>{s=mod(s);if(!s||p.equals(P.ZERO))return P.ZERO;return P.fromHex(native.secpMul(Buffer.from(p.toRawBytes(false)),bytes(s)));};
function rand(limit=q){let x;do{x=num(randomBytes(Math.ceil(limit.toString(2).length/8)));}while(x===0n||x>=limit);return x;}
function inv(a,n=q){let t=0n,nt=1n,r=n,nr=((a%n)+n)%n;while(nr){const d=r/nr;[t,nt]=[nt,t-d*nt];[r,nr]=[nr,r-d*nr];}assert.equal(r,1n);return ((t%n)+n)%n;}
function gcd(a,b){while(b)[a,b]=[b,a%b];return a;}
function pow(a,b,n){return num(native.modPow(bigintBytes(a),bigintBytes(b),bigintBytes(n)));}
function paillier(){
 const p=generatePrimeSync(1536,{bigint:true});let pp;do{pp=generatePrimeSync(1536,{bigint:true});}while(pp===p);
 const N=p*pp,lambda=(p-1n)*(pp-1n)/gcd(p-1n,pp-1n);return {N,N2:N*N,lambda,mu:inv(lambda,N)};
}
function enc(pk,m){assert(m>=0n&&m<pk.N);let r;do{r=rand(pk.N);}while(gcd(r,pk.N)!==1n);return ((1n+pk.N*m)*pow(r,pk.N,pk.N2))%pk.N2;}
function dec(sk,c){assert(c>0n&&c<sk.N2&&gcd(c,sk.N)===1n);const a=pow(c,sk.lambda,sk.N2);assert((a-1n)%sk.N===0n);return ((a-1n)/sk.N*sk.mu)%sk.N;}
function challenge(tag,context,...items){return mod(num(hash(Buffer.from('AMHL-ECDSA/Fig5/'+tag),context,...items)));}
function proveKnowledge(secret,Y,context){const t=rand(),A=mul(G,t),e=challenge('knowledge',context,point(Y),point(A));return pack(point(A),bytes(mod(t+e*secret)));}
function verifyKnowledge(Y,proof,context){const [ab,zb]=unpack(proof),A=read(ab),z=num(zb);assert(z<q);const e=challenge('knowledge',context,point(Y),ab);assert(mul(G,z).equals(A.add(mul(Y,e))),'knowledge proof');}
function proveEqual(secret,Y,R,Rp,context){const t=rand(),A=mul(G,t),B=mul(Y,t),e=challenge('equal-log',context,point(Y),point(R),point(Rp),point(A),point(B));return pack(point(A),point(B),bytes(mod(t+e*secret)));}
function verifyEqual(Y,R,Rp,proof,context){const [ab,bb,zb]=unpack(proof),A=read(ab),B=read(bb),z=num(zb);assert(z<q);const e=challenge('equal-log',context,point(Y),point(R),point(Rp),ab,bb);assert(mul(G,z).equals(A.add(mul(R,e)))&&mul(Y,z).equals(B.add(mul(Rp,e))),'equal-log proof');}
function sigValid(r,s,m,Q){
 if(r<=0n||r>=q||s<=0n||s>q/2n)return false;
 try{return ec.verify(Buffer.concat([bytes(r),bytes(s)]),m,Q.toRawBytes(false),{lowS:true,prehash:false});}catch{return false;}
}
function ethereumSig(r,s,m,Q){
 const address=computeAddress('0x'+Q.toHex(false));
 for(const v of [27,28]){const signature=Buffer.concat([bytes(r),bytes(s),Buffer.from([v])]);try{if(recoverAddress(m,'0x'+signature.toString('hex'))===address)return signature;}catch{}}
 throw Error('signature is not recoverable by Ethereum');
}
const low=s=>s>q/2n?q-s:s;
function fixture(k){
 assert(k>=1&&k<=10);
 return {k,channels:Array.from({length:k+1},()=>{
  const x0=rand(),x1=rand(),Q=mul(G,mod(x0*x1)),sk=paillier(),pk={N:sk.N,N2:sk.N2};
  return {id:randomBytes(32),leftBalance:(1n<<63n)-1n,rightBalance:1n<<63n,version:1n,Q,
   leftKey:{x0,sk},rightKey:{x1,pk,c:enc(pk,x0)}};
 })};
}
async function payment(f,transport){
 const start=performance.now(),n=f.k+1,sid=randomBytes(32),amount=3n;
 let totalBytes=0,frames=0,delivery=0;const phases={};
 async function send(phase,src,dst,anonymous,body){const packet=pack(Buffer.from(phase),body);totalBytes+=packet.length;frames++;phases[phase]=(phases[phase]||0)+packet.length;const t=performance.now();const got=transport?await (phase==='setup_ack'?transport.reply(src,dst,anonymous,packet):transport.send(src,dst,anonymous,packet)):Buffer.from(packet);delivery+=performance.now()-t;const [label,payload]=unpack(got);assert.equal(label.toString(),phase);return payload;}
 const ys=Array.from({length:n},()=>rand()),Y=[],prefix=[];let sum=0n;
 for(let i=0;i<n;i++){sum=mod(sum+ys[i]);prefix.push(sum);Y.push(mul(G,sum));}
 const states=[];
 // Sequential Setup with explicit verification acknowledgement (deployment variant).
 for(let j=0;j<n;j++){
  const i=j+1;
  if(i<n){const ctx=pack(sid,u(i)),proof=proveKnowledge(prefix[i],Y[i],ctx);
   const [left,right,offset,pi]=unpack(await send('setup',0,i,true,pack(point(Y[i-1]),point(Y[i]),bytes(ys[i]),proof)));
   const a=read(left),b=read(right),y=num(offset);assert(y<q);verifyKnowledge(b,pi,ctx);assert(b.equals(a.add(mul(G,y))));states[i]={left:a,right:b,offset:y};
  }else{const [last,opening]=unpack(await send('setup',0,n,true,pack(point(Y[n-1]),bytes(sum))));states[n]={left:read(last),opening:num(opening)};assert(mul(G,states[n].opening).equals(states[n].left));}
  const ack=await send('setup_ack',i,0,true,hash(sid,u(i)));
  assert(ack.equals(hash(sid,u(i))));
 }
 const locks=[];
 for(let i=0;i<n;i++){
  const ch=f.channels[i],L=ch.leftKey,R=ch.rightKey;assert(ch.leftBalance>=amount);assert(Y[i].equals(states[i+1].left));
  const message=pack(Buffer.from('AMHL-ECDSA/channel-final/v1'),ch.id,sid,u(ch.version+1n),u(ch.leftBalance-amount),u(ch.rightBalance+amount));
  const m=Buffer.from(getBytes(keccak256(message))),e=mod(num(m)),ctx=pack(sid,u(i),point(ch.Q),m);
  const r0=rand(),r1=rand(),R0=mul(G,r0),R1=mul(G,r1),Rp0=mul(Y[i],r0),Rp1=mul(states[i+1].left,r1);
  const pi0=proveEqual(r0,Y[i],R0,Rp0,ctx),pi1=proveEqual(r1,states[i+1].left,R1,Rp1,ctx);
  const opening=randomBytes(32),committed=pack(point(R1),point(Rp1),pi1),commitment=hash(Buffer.from('AMHL-ECDSA/coin-commit'),ctx,opening,committed);
  const com=await send('lock',i+1,i,false,commitment);
  const [r0b,rp0b,p0]=unpack(await send('lock',i,i+1,false,pack(point(R0),point(Rp0),pi0)));
  const recvR0=read(r0b),recvRp0=read(rp0b);verifyEqual(states[i+1].left,recvR0,recvRp0,p0,ctx);
  const jointR=mul(recvRp0,r1),rx=jointR.toAffine().x;assert(rx>0n&&rx<q,'Ethereum-recoverable nonce');
  const r1inv=inv(r1),a=mod(rx*r1inv*R.x1),b=mod(e*r1inv)+rand(q*q)*q;
  const encrypted=(pow(R.c,a,R.pk.N2)*enc(R.pk,b))%R.pk.N2;
  const [salt,r1b,rp1b,p1,cb]=unpack(await send('lock',i+1,i,false,pack(opening,point(R1),point(Rp1),pi1,bytes(encrypted,768))));
  assert(hash(Buffer.from('AMHL-ECDSA/coin-commit'),ctx,salt,pack(r1b,rp1b,p1)).equals(com),'coin commitment');
  const recvR1=read(r1b),recvRp1=read(rp1b);verifyEqual(Y[i],recvR1,recvRp1,p1,ctx);
  const leftR=mul(recvRp1,r0);assert(leftR.equals(jointR));
  const s=mod(dec(L.sk,num(cb)));assert(mul(recvR1,s).equals(mul(ch.Q,rx).add(mul(G,e))),'left partial signature');
  const sprime=mod(s*inv(r0)),delivered=num(await send('lock',i,i+1,false,bytes(sprime)));
  assert(delivered<q&&mul(recvR0,mod(delivered*r1)).equals(mul(ch.Q,rx).add(mul(G,e))),'right partial signature');
  locks[i]={r:rx,sprime:delivered,m,message,Q:ch.Q};
 }
 // The receiver adapts its incoming lock. Each relay extracts the next
 // preimage from the downstream low-s signature, handling its sign ambiguity.
 let current={r:locks[n-1].r,s:low(mod(locks[n-1].sprime*inv(states[n].opening)))};
 let receiverCredit=null;
 for(let i=n-1;i>=0;i--){
  const ch=f.channels[i],lock=locks[i];assert(sigValid(current.r,current.s,lock.m,lock.Q));
  const signature=ethereumSig(current.r,current.s,lock.m,lock.Q);
  const delivered=await send('release',i+1,i,false,signature);
  assert.equal(recoverAddress(lock.m,'0x'+delivered.toString('hex')),computeAddress('0x'+lock.Q.toHex(false)));
  assert(sigValid(num(delivered.subarray(0,32)),num(delivered.subarray(32,64)),lock.m,lock.Q));
  const ack=await send('release',i,i+1,false,hash(lock.message,delivered));assert(ack.equals(hash(lock.message,signature)));
  ch.leftBalance-=amount;ch.rightBalance+=amount;ch.version++;ch.lastSignature=signature;ch.lastMessage=lock.message;ch.lastDigest=lock.m;
  if(i===n-1)receiverCredit=performance.now()-start;
  if(i>0){
   const prior=locks[i-1],ratio=mod(lock.sprime*inv(current.s));let next=null;
   for(const extracted of [ratio,mod(-ratio)]){const y=mod(extracted-states[i].offset);if(y===0n)continue;const candidate={r:prior.r,s:low(mod(prior.sprime*inv(y)))};if(sigValid(candidate.r,candidate.s,prior.m,prior.Q)){next=candidate;break;}}
   assert(next,'reverse adaptation failed');current=next;
  }
 }
 return {k:f.k,elapsed_ms:performance.now()-start,receiver_credit_ms:receiverCredit,bytes:totalBytes,frames,aggregate_delivery_ms:delivery,paillier_modulus_bits:3072,...Object.fromEntries(Object.entries(phases).map(([k,v])=>[k+'_bytes',v]))};
}
module.exports={fixture,payment,proveKnowledge,verifyKnowledge,proveEqual,verifyEqual,point,read,mul,rand,G,q,mod,inv,sigValid};
