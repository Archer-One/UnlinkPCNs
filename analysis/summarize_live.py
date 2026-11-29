"""Summarize measured Tor/TCP payments. No calibration or latency substitution."""
from pathlib import Path
import argparse, json, statistics
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--path',type=Path,required=True);p.add_argument('--batch',type=Path,required=True)
p.add_argument('--mode',choices=['tor','tcp'],default='tor')
a=p.parse_args();out=Path(__file__).resolve().parent/'regenerated';out.mkdir(exist_ok=True)
rows=[]
for file,experiment in [(a.path,'path'),(a.batch,'batch')]:
 records=[json.loads(line) for line in file.read_text().splitlines()]
 configs=[r for r in records if r.get('type')=='configuration'];assert len(configs)==1 and configs[0]['mode']==a.mode
 assert not any(r.get('type')=='fatal' for r in records),'Input contains failed execution'
 for r in records:
  if r.get('type')!='trial' or r.get('experiment')!=experiment:continue
  assert r['success'];is_u=r['protocol']=='unlink-bp++'
  for m in r['messages']:assert m['transport']==('tor' if a.mode=='tor' and m['anonymous'] else 'tcp'),'Transport routing mismatch'
  rows.append(dict(protocol=r['protocol'],experiment=experiment,k=r['k'],batch_n=r.get('batch_n'),index=r['index'],receipt_ms=r['elapsed_ms'] if is_u else r['receiver_credit_ms'],complete_ms=r['elapsed_ms'],bytes=r['bytes']))
protocols=['unlink-bp++','amhl-ecdsa-sequential-ack'];paths=[];batches=[]
for protocol in protocols:
 for k in [2,4,6,8,10,12]:
  rr=[r for r in rows if r['protocol']==protocol and r['experiment']=='path' and r['k']==k]
  assert len(rr)==100 and len({r['index'] for r in rr})==100,'Incomplete or duplicate path trials'
  paths.append(dict(protocol=protocol,k=k,n=len(rr),mean_receipt_ms=statistics.mean(r['receipt_ms'] for r in rr),max_complete_ms=max(r['complete_ms'] for r in rr),mean_bytes=statistics.mean(r['bytes'] for r in rr)))
 for n in [20,40,60,80,100,120]:
  rr=[r for r in rows if r['protocol']==protocol and r['experiment']=='batch' and r['batch_n']==n]
  assert len(rr)==n and len({r['index'] for r in rr})==n and all(r['k']==3 for r in rr),'Incomplete or duplicate batch trials'
  batches.append(dict(protocol=protocol,k=3,n=n,total_receipt_ms=sum(r['receipt_ms'] for r in rr),total_complete_ms=sum(r['complete_ms'] for r in rr),total_bytes=sum(r['bytes'] for r in rr)))
maxima={protocol:max(r['complete_ms'] for r in rows if r['protocol']==protocol) for protocol in protocols}
summary=dict(max_complete_ms=maxima,mode=a.mode,measurement='Measured receipt timers; no calibration applied. Batch values are sums of per-payment intervals.',sample_count=len(rows),path=paths,batch=batches)
(out/'summary.json').write_text(json.dumps(summary,indent=2));(out/'payments.json').write_text(json.dumps(rows,indent=2));print('Wrote measured summaries for',len(rows),'payments')
