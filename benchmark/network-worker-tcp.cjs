'use strict';
const {parentPort,workerData}=require('node:worker_threads');
const fs=require('fs'),path=require('path'),net=require('net'),tls=require('tls');
const N=14,base=workerData.base||23150,certs=path.join(__dirname,'certs');
const cert=Array.from({length:N},(_,i)=>fs.readFileSync(path.join(certs,i+'.crt')));
const key=Array.from({length:N},(_,i)=>fs.readFileSync(path.join(certs,i+'.key')));
const connections=new Map(),servers=[],pending=new Map(),receivedSockets=new Map();
function track(s,src,dst,anon,authenticate){
 connections.set(`${src}:${dst}:${anon}:${authenticate}`,s);

 let buf=Buffer.alloc(0);
 s.on('data',b=>{buf=Buffer.concat([buf,b]);while(buf.length>=8){let len=buf.readUInt32BE(0);if(len>4e6){s.destroy();return;}if(buf.length<8+len)break;let id=buf.readUInt32BE(4),body=buf.subarray(8,8+len);buf=buf.subarray(8+len);if(pending.has(id)){clearTimeout(pending.get(id));pending.delete(id);parentPort.postMessage({id,payload:body});}}});
 s.on('error',e=>parentPort.postMessage({type:'socket-error',error:e.message}));
 s.on('close',()=>{for(const [k,v]of connections)if(v===s)connections.delete(k);});s.setNoDelay(true);
}
function readN(s,n){return new Promise((resolve,reject)=>{let chunks=[],size=0;function data(b){chunks.push(b);size+=b.length;if(size>=n){cleanup();let all=Buffer.concat(chunks);s.pause();if(all.length>n)s.unshift(all.subarray(n));resolve(all.subarray(0,n));}}function err(e){cleanup();reject(e);}function cleanup(){s.off('data',data);s.off('error',err);}s.on('data',data);s.once('error',err);s.resume();});}
async function socks(host,port){
 const s=net.connect(workerData.socks||19050,'127.0.0.1');s.setTimeout(45000,()=>s.destroy(Error('SOCKS timeout')));await new Promise((r,j)=>{s.once('connect',r);s.once('error',j);});s.write(Buffer.from([5,1,0]));let r=await readN(s,2);if(r[1]!==0)throw Error('SOCKS auth');let name=Buffer.from(host),p=Buffer.alloc(2);p.writeUInt16BE(port);s.write(Buffer.concat([Buffer.from([5,1,0,3,name.length]),name,p]));r=await readN(s,4);if(r[1]!==0)throw Error('SOCKS connect reply '+r[1]);if(r[3]===1)await readN(s,6);else if(r[3]===4)await readN(s,18);else if(r[3]===3){let l=await readN(s,1);await readN(s,l[0]+2);}s.setTimeout(0);return s;
}
async function connect(src,dst,anon,authenticate=true){
 let old=connections.get(`${src}:${dst}:${anon}:${authenticate}`);if(old&&!old.destroyed)return old;
 let sock;if(anon){const host=fs.readFileSync(path.join(workerData.onions,'hs'+dst,'hostname'),'utf8').trim();sock=await socks(host,80);}
 const opts={...(authenticate?{key:key[src],cert:cert[src]}:{}),ca:[cert[dst]],rejectUnauthorized:true,checkServerIdentity:(_h,c)=>c.subject.CN===`actor-${dst}`?undefined:Error('peer mismatch'),servername:`actor-${dst}`};
 if(sock)opts.socket=sock;else{opts.host='127.0.0.1';opts.port=base+dst;}
 let s=tls.connect(opts);await new Promise((r,j)=>{s.once('secureConnect',r);s.once('error',j);});
 // Client and accepted sockets are opposite directions of the same stream.
 // Only the client socket is selected for canonical src->dst sends.
 track(s,src,dst,anon,authenticate);s.resume();return s;
}
// Accepted socket tracking is directional to avoid replacing the client endpoint.
function accept(s,dst){const peer=s.getPeerCertificate();if(peer.raw&&!s.authorized){s.destroy();return;}let buf=Buffer.alloc(0);s.setNoDelay(true);s.on('error',()=>{});s.on('data',b=>{buf=Buffer.concat([buf,b]);while(buf.length>=8){let len=buf.readUInt32BE(0);if(len>4e6){s.destroy();return;}if(buf.length<8+len)break;let id=buf.readUInt32BE(4),body=buf.subarray(8,8+len);buf=buf.subarray(8+len);receivedSockets.set(id,s);if(pending.has(id)){clearTimeout(pending.get(id));pending.delete(id);parentPort.postMessage({id,payload:body});} }});socketsAccepted.push(s);}
const socketsAccepted=[];
parentPort.on('message',async m=>{try{
 if(m.type==='prepare'){
  const pairs=[];for(let i=0;i<m.k+1;i++)pairs.push([i,i+1,false]);
  for(const i of (m.protocol==='unlink'?[m.k+1]:Array.from({length:m.k+1},(_,j)=>j+1)))pairs.push([0,i,true]);
  // Preserve distinct sender->receiver streams. Reverse anonymous responses use
  // a separately pre-established stream, so receiving authentication is explicit.
  if(m.protocol==='unlink')pairs.push([m.k+1,0,true]);
  for(const [a,b,anonymous]of pairs){const an=anonymous&&!m.directOnly;let ok=false;for(let attempt=0;attempt<3;attempt++){try{await connect(a,b,an,!an||m.protocol==='unlink');if(!an)await connect(b,a,an,true);ok=true;break;}catch(e){parentPort.postMessage({type:'connection-retry',src:a,dst:b,anon:an,attempt,error:e.message});}}if(!ok)throw Error('cannot establish stream '+a+' -> '+b);}
  parentPort.postMessage({id:m.id,ready:true});
 }else if(m.type==='reply'){
  const s=receivedSockets.get(m.replyTo);if(!s||s.destroyed)throw Error('reply stream unavailable');receivedSockets.delete(m.replyTo);
  const b=Buffer.from(m.payload),h=Buffer.alloc(8);h.writeUInt32BE(b.length);h.writeUInt32BE(m.id,4);
  pending.set(m.id,setTimeout(()=>{pending.delete(m.id);parentPort.postMessage({id:m.id,error:'reply delivery timeout'});},60000));s.write(Buffer.concat([h,b]));
 }else if(m.type==='send'){
  // Direction is selected explicitly; no echo request/response is added.
  const s=await connect(m.src,m.dst,m.anon,m.authenticate);
  const b=Buffer.from(m.payload),h=Buffer.alloc(8);h.writeUInt32BE(b.length);h.writeUInt32BE(m.id,4);
  pending.set(m.id,setTimeout(()=>{pending.delete(m.id);parentPort.postMessage({id:m.id,error:'delivery timeout'});},60000));s.write(Buffer.concat([h,b]));
 }else if(m.type==='close'){for(const s of connections.values())s.destroy();for(const s of socketsAccepted)s.destroy();for(const s of servers)s.close();process.exit(0);}
 }catch(e){parentPort.postMessage({id:m.id,error:e.stack});}});
(async()=>{for(let i=0;i<N;i++)for(const anonymous of (workerData.anonOnly?[true]:[false,true])){
 let s=tls.createServer({key:key[i],cert:cert[i],ca:cert,requestCert:true,rejectUnauthorized:!anonymous},x=>accept(x,i));s.on('tlsClientError',()=>{});await new Promise((r,j)=>{s.once('error',j);s.listen(base+i+(anonymous?100:0),'127.0.0.1',r);});servers.push(s);
}parentPort.postMessage({type:'ready'});})();
