const {Worker}=require('node:worker_threads');
class Transport{
 constructor(mode,onions){if(!['tor','tcp','memory'].includes(mode))throw Error('Invalid transport mode');this.mode=mode;this.seq=0;this.pending=new Map();this.trace=[];this.lastDeliveries=new Map();this.worker=new Worker(require.resolve('./network-worker-tcp.cjs'),{workerData:{onions}});this.ready=new Promise((r,j)=>{this.worker.on('message',m=>{if(m.type==='ready'){r();return;}if(m.type==='connection-retry')console.log('connection-retry',m);if(m.id&&this.pending.has(m.id)){const {resolve,reject,timer}=this.pending.get(m.id);clearTimeout(timer);this.pending.delete(m.id);m.error?reject(Error(m.error)):resolve(m.payload?Buffer.from(m.payload):m);} });this.worker.on('error',j);});}
 request(m){return new Promise((resolve,reject)=>{const id=++this.seq;const timer=setTimeout(()=>{this.pending.delete(id);reject(Error('transport operation timeout'));},900000);this.pending.set(id,{resolve,reject,timer});if(m.type==='send')this.lastDeliveries.set(`${m.src}:${m.dst}:${m.anon}`,id);this.worker.postMessage({...m,id});});}
 async prepare(protocol,k){this.protocol=protocol;await this.ready;if(this.mode!=='memory')return this.request({type:'prepare',protocol,k,directOnly:this.mode==='tcp'});}
 async send(src,dst,anon,payload){const start=performance.now();let r;
 if(this.mode==='memory')r=Buffer.from(payload);else r=await this.request({type:'send',src,dst,anon:this.mode==='tor'&&anon,authenticate:!anon||this.protocol==='unlink'||this.mode!=='tor',payload});
 this.trace.push({src,dst,anonymous:anon,transport:this.mode==='tor'&&anon?'tor':this.mode==='memory'?'memory':'tcp',bytes:payload.length,delivery_ms:performance.now()-start});return r;}
 async reply(src,dst,anon,payload){const start=performance.now();let r;if(this.mode==='memory')r=Buffer.from(payload);else {const replyTo=this.lastDeliveries.get(`${dst}:${src}:${this.mode==='tor'&&anon}`);if(!replyTo)throw Error('no incoming request to acknowledge');r=await this.request({type:'reply',replyTo,payload});}this.trace.push({src,dst,anonymous:anon,transport:this.mode==='tor'&&anon?'tor':this.mode==='memory'?'memory':'tcp',reply:true,bytes:payload.length,delivery_ms:performance.now()-start});return r;}
 reset(){this.trace=[];}
 async close(){this.worker.postMessage({type:'close'});await this.worker.terminate();}
}
module.exports={Transport};
