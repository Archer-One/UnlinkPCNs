"""Check reproduced metrics against archived reference values, ignoring local paths."""
from pathlib import Path
import json, math
here=Path(__file__).resolve().parent
for name in ['summary.json','receipt-payments.json']:
 actual=json.loads((here/'regenerated'/name).read_text());expected=json.loads((here/'reference'/name).read_text())
 if name=='summary.json':
  for field in ['path','batch','calibration','sample_count']:assert actual[field]==expected[field],field
 else: assert actual==expected
for name in ['timing-check-results.json','slot-guidance-maxima.json']:
 actual=json.loads((here/'regenerated'/name).read_text());expected=json.loads((here/'reference'/name).read_text())
 key='checks' if name.startswith('timing') else 'maxima';assert actual[key]==expected[key],name
assert json.loads((here/'regenerated/timing-check-results.json').read_text())['status']=='passed'
# Check the preserved calibration means and the explicitly derived size estimates.
raw=[json.loads(l) for l in (here/'raw/tor-calibration.jsonl').read_text().splitlines()]
cal=json.loads((here/'calibration.json').read_text()); measured={r['bytes']:r for r in cal if r['protocol']=='unlink' and 'method' not in r}
for row in cal:
 if 'method' in row:
  lo,hi=[measured[n] for n in row['anchor_bytes']];w=(row['bytes']-lo['bytes'])/(hi['bytes']-lo['bytes'])
  assert math.isclose(row['tor_mean_ms'],lo['tor_mean_ms']+w*(hi['tor_mean_ms']-lo['tor_mean_ms']),abs_tol=1e-8)
 else:
  for mode in ['tcp','tor']:
   rr=[r['delivery_ms'] for r in raw if r.get('type')=='trial' and r['protocol']==row['protocol'] and r['bytes']==row['bytes'] and r.get('reply',False)==row['reply'] and r['mode']==mode]
   assert len(rr)==200
   assert math.isclose(sum(rr)/len(rr),row[mode+'_mean_ms'],abs_tol=1e-8)
print('PASS: payment statistics, maxima, calibration and timing-check counts match the archive.')
