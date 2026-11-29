const {T}=require('./schedule.cjs');
const timetable={...T,maxRelays:12,reply:1400,lock:7000,candidate:12000,payerLock:14800,lockAck:15800,link:16200,release:21400,lastRelaySend:24000,reverseStep:2200,terminalWork:1800,final:48200,counter:51000,terminalCut:26000,spacing:7000,grid:1000,gridOrigin:22000,inclusion:800,recoveryWork:2000,cooperativeGrace:2800,releaseBound:6800,tickTolerance:100,cashStart:112000,cash:114000,syncBound:96000,anonymousBound:3600,prep:211000,close:215000,expiryBound:215000,nextOpen:219000,epoch:220000,response:660000};
module.exports=timetable;
