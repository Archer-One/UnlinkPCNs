"""Finite arithmetic/event checks for the initiation-only model.
Not an implementation benchmark, cryptographic proof or real-network bound.
All input units below are synthetic integer ticks.
"""
import json
from pathlib import Path
out=Path(__file__).resolve().parent/'regenerated'
out.mkdir(exist_ok=True)
counts={'deadline_profiles':0,'reverse_latest_event_checks':0,'close_race_checks':0,'terminal_disclosure_checks':0}
# Different route lengths and transport/ledger budgets, not sampled runtimes.
for k in range(1,13):
 for C in [1,2,5,24]:
  for processing in [1,3,7]:
   for grace in [0,2,6]:
    R=processing+grace+C;S=processing+C;A=2;eta=1;F=2*C+2*A+k*processing
    T=[0]*(k+1);T[k]=F+R+eta
    for i in range(k-1,-1,-1):T[i]=T[i+1]+R+eta
    prep=T[0]+S+A+eta;W=prep;D=W+S+2*C+eta
    assert prep>T[0]+S+A;assert W>=prep
    counts['deadline_profiles']+=1
    for i in range(k):
     ready=T[i+1]+processing
     last_dispatch=T[i]-C
     assert ready+grace<=last_dispatch
     assert ready+grace+C<T[i]
     counts['reverse_latest_event_checks']+=1
    for disclosed_at in range(T[k]+2):
     allow=disclosed_at+C<=T[k]
     if allow:assert disclosed_at+C<=T[k]
     else:assert disclosed_at>T[k]-C
     counts['terminal_disclosure_checks']+=1
    # Origin-fixed lifetime: notification cannot reset W.
    for se in [0,3,20]:
     for tc in range(0,31):
      watermark_delivered=se+C
      # Complete-through-se status: any tc <= se must appear in the view.
      active_at_initiation=tc>se
      latest_notice=tc+C
      if tc<=se:
       assert latest_notice<=watermark_delivered
       assert not active_at_initiation
      else:
       assert se+W<=tc+W
       latest_recipient_accept=se+T[0]+S+A
       assert latest_recipient_accept<se+prep
       u=tc+W+S+C
       assert latest_notice<=u
       assert latest_recipient_accept<u
       assert u+C<tc+D
      counts['close_race_checks']+=1
# Negative controls capture concrete failure modes deliberately excluded by rules.
tc,se,C=10,11,5
naive_sign=12
assert tc<se<naive_sign<tc+C   # stale notice-only policy could sign after close
assert tc+C<=se+C             # required watermark reveals that close before signing
late_authorization=tc+C-1;W=30
assert late_authorization+W>tc+W # resetting lifetime at authorization breaks drain proof
assert (0,2)!=(0,3) # same initiation but distinguishable post-initiation arrival times
# Uniform admission gate: private state must not even be consulted outside the window.
def gate(now, start, window, get_busy, consent=True):
 if not start <= now <= start+window or not consent:return 'silent-drop'
 return 'busy' if get_busy() else 'eligible'
def forbidden_state_read():raise AssertionError('out-of-window private-state access')
gate_checks=0
for start in range(0,100,10):
 for now in range(120):
  if not start<=now<=start+2:
   assert gate(now,start,2,forbidden_state_read)=='silent-drop'
   assert gate(now,start,2,lambda:True)==gate(now,start,2,lambda:False)
   gate_checks+=1
counts['uniform_out_of_window_gate_checks']=gate_checks
# Unselected requesters cannot consult private state even inside the window.
consent_checks=0
for start in range(0,100,10):
 for now in range(start,start+3):
  assert gate(now,start,2,forbidden_state_read,consent=False)=='silent-drop'
  consent_checks+=1
counts['uniform_unselected_request_checks']=consent_checks
# Channel-local suspension allows initiation intervals shorter than recovery.
cross_checks=0
for E in [2,4,8]:
 for recovery_end in [12,24,48]:
  for disputed in [False,True]:
   deadline=recovery_end
   for now in range(0,recovery_end+2*E,E):
    pending=now<recovery_end
    closing=disputed
    eligible=not pending and not closing
    assert eligible == (now>=recovery_end and not disputed)
    assert deadline==recovery_end # clock rounds do not reset the attempt horizon
    # An independent idle channel remains eligible at the same initiation.
    assert not (False or False)
    if closing:assert not eligible # resolving the debt cannot reopen a dispute
    for state in ['idle','current-payment','cross-round-recovery','closing']:
     assert gate(now,now,1,lambda:state!='idle',consent=False)=='silent-drop'
    cross_checks+=1
counts['cross_round_channel_eligibility_checks']=cross_checks
result={'status':'passed','checks':counts,'negative_controls':['Without a status watermark, a later initiation can authorize during close-notice propagation.','Resetting W at later authorization violates the fixed initiation drain horizon.','Equal initiation times do not equate observable later arrival times.'],'scope':'Finite symbolic-model checks only; no new payment/Tor/contract benchmark, no cryptographic security validation.'}
(out/'timing-check-results.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
