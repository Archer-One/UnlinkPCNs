"""Generate fresh, local-only TLS identities. Never ship generated private keys."""
from pathlib import Path
import shutil, subprocess
here = Path(__file__).resolve().parent
openssl = shutil.which('openssl')
if not openssl: raise SystemExit('Install OpenSSL and add it to PATH.')
(here/'certs').mkdir(exist_ok=True)
for i in range(14):
 key=here/'certs'/f'{i}.key'; cert=here/'certs'/f'{i}.crt'
 if not key.exists() or not cert.exists():
  subprocess.run([openssl,'req','-x509','-newkey','rsa:2048','-nodes','-keyout',str(key),'-out',str(cert),'-days','30','-subj',f'/CN=actor-{i}','-sha256'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
 key.chmod(0o600)
print('Prepared 14 local TLS identities (30-day certificates).')
