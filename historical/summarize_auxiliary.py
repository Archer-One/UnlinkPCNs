"""Recompute normal-path maxima and mean gas from archived per-trial records."""
import json, statistics
from pathlib import Path
here=Path(__file__).resolve().parent;out=here/'regenerated';out.mkdir(exist_ok=True)
r=json.loads((out/'receipt-payments.json').read_text());r=[x for x in r if x['protocol']=='unlink-bp++']
metrics={'tcp_complete_ms':lambda x:x['old_complete_ms'],'tor_estimated_complete_ms':lambda x:x['old_complete_ms']+x['tor_estimated_receipt_ms']-x['tcp_receipt_ms']}
maxima={name:{'value':f(max(r,key=f)),'trial':max(r,key=f)} for name,f in metrics.items()}
(out/'slot-guidance-maxima.json').write_text(json.dumps({'sample_count':len(r),'maxima':maxima},indent=2))
summary={}
for protocol,name in [('UnlinkPCN','gas.jsonl'),('AMHL-ECDSA','amhl-ecdsa-gas.jsonl')]:
 rows=[json.loads(l) for l in (here/'raw/gas'/name).read_text().splitlines()]
 groups={}
 for row in rows:
  if row['op']=='deployment':continue
  key=(row['batch'],row.get('edge')); group=groups.setdefault(key,{'open':0,'close':0})
  group['open' if row['op'] in ['user_fund','relay_fund_activate'] else 'close']+=row['gas']
 assert len(groups)==10
 summary[protocol]={'channels':len(groups),**{key:statistics.mean(x[key] for x in groups.values()) for key in ['open','close']}}
 summary[protocol]['total']=summary[protocol]['open']+summary[protocol]['close']
(out/'gas-summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps({'maxima_ms':{k:v['value'] for k,v in maxima.items()},'gas':summary},indent=2))
