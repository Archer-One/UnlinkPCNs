from pathlib import Path
import json,statistics,hashlib
here=Path(__file__).resolve().parent;out=here/'regenerated';out.mkdir(exist_ok=True)
cal=json.loads((here/'calibration.json').read_text());lookup={(r['protocol'],r['bytes'],r.get('reply',False)):r['tor_mean_ms'] for r in cal}
inputs=[(here/'raw/path-tcp.jsonl','path'),(here/'raw/batch-source-tcp.jsonl','batch')];rows=[];provenance=[]
for p,exp in inputs:
 provenance.append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
 for line in p.read_text().splitlines():
  r=json.loads(line)
  if r.get('type')!='trial' or r.get('experiment')!=exp:continue
  assert r['success'];is_u=r['protocol']=='unlink-bp++';proto='unlink' if is_u else 'amhl-ecdsa'
  if is_u:receipt=r['elapsed_ms'];prefix=r['messages']
  else:
   receipt=r['receiver_credit_ms'];assert 0<receipt<=r['elapsed_ms'];prefix=r['messages'][:-2*r['k']]
   assert len(prefix)==r['frames']-2*r['k'];assert not any(m['anonymous'] for m in r['messages'][len(prefix):])
  anon=[m for m in prefix if m['anonymous']];assert len(anon)==(3 if is_u else 2*(r['k']+1))
  correction=sum(lookup[(proto,m['bytes'],m.get('reply',False))]-m['delivery_ms'] for m in anon)
  rows.append(dict(protocol=r['protocol'],experiment=exp,k=r['k'],batch_n=r.get('batch_n'),index=r['index'],tcp_receipt_ms=receipt,tor_estimated_receipt_ms=receipt+correction,old_complete_ms=r['elapsed_ms'],excluded_post_receipt_ms=r['elapsed_ms']-receipt,anonymous_messages_before_receipt=len(anon),communication_complete_bytes=r['bytes']))
assert len(rows)==2040
ps=['unlink-bp++','amhl-ecdsa-sequential-ack'];paths=[];batches=[]
for p in ps:
 for k in [2,4,6,8,10,12]:
  rr=[r for r in rows if r['protocol']==p and r['experiment']=='path' and r['k']==k];assert len(rr)==100
  paths.append(dict(protocol=p,k=k,n=100,tcp_mean_ms=statistics.mean(r['tcp_receipt_ms'] for r in rr),tor_estimated_mean_ms=statistics.mean(r['tor_estimated_receipt_ms'] for r in rr),mean_bytes=statistics.mean(r['communication_complete_bytes'] for r in rr),excluded_post_receipt_mean_ms=statistics.mean(r['excluded_post_receipt_ms'] for r in rr)))
 for n in [20,40,60,80,100,120]:
  rr=[r for r in rows if r['protocol']==p and r['experiment']=='batch' and r['batch_n']==n];assert len(rr)==n
  batches.append(dict(protocol=p,k=3,n=n,tcp_measured_total_ms=sum(r['tcp_receipt_ms'] for r in rr),tor_estimated_total_ms=sum(r['tor_estimated_receipt_ms'] for r in rr),total_bytes=sum(r['communication_complete_bytes'] for r in rr)))
s={'metric':'Start to verified recipient credit. Batch y is sum of receipt intervals, not batch wall-clock makespan. Communication remains complete-payment application bytes.','path':paths,'batch':batches,'calibration':cal,'inputs':provenance,'sample_count':len(rows),'receipt_scope':'AMHL receiver_credit_ms after terminal release and acknowledgement; all anonymous setup messages precede this event; 2*k later public release messages excluded. Unlink elapsed_ms ends after verification and recipient state update.'}
(out/'summary.json').write_text(json.dumps(s,indent=2));(out/'receipt-payments.json').write_text(json.dumps(rows,indent=2))
for k in [2,4,6,8,10,12]:
 u=next(r for r in paths if r['protocol']==ps[0] and r['k']==k);a=next(r for r in paths if r['protocol']==ps[1] and r['k']==k);print(k,round(u['tor_estimated_mean_ms']/1000,6),round(a['tor_estimated_mean_ms']/1000,6),'speedup',round(a['tor_estimated_mean_ms']/u['tor_estimated_mean_ms'],4),'tcp',u['tcp_mean_ms'],a['tcp_mean_ms'])
for n in [20,40,60,80,100,120]:
 u=next(r for r in batches if r['protocol']==ps[0] and r['n']==n);a=next(r for r in batches if r['protocol']==ps[1] and r['n']==n);print('batch',n,u['tor_estimated_total_ms']/1000,a['tor_estimated_total_ms']/1000,a['tor_estimated_total_ms']/u['tor_estimated_total_ms'])
