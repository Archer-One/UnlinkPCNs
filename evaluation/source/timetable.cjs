const {T}=require('./schedule.cjs');
const timetable={...T,maxRelays:10,reply:1400,lock:7000,candidate:12000,payerLock:14800,lockAck:15800,link:16200,release:21400,lastRelaySend:24000,reverseStep:2200,terminalWork:1800,final:43800,counter:46600,terminalCut:26000,spacing:7000,grid:1000,gridOrigin:22000,inclusion:800,recoveryWork:2000,cooperativeGrace:2800,releaseBound:6800,tickTolerance:100,cashStart:98000,cash:100000,syncBound:80000,anonymousBound:3600,prep:181000,close:185000,expiryBound:185000,nextOpen:189000,epoch:190000,response:570000};
module.exports=timetable;
