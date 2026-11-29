"""Generate portable Tor configs; no Tor identities or local proxy settings shipped."""
from pathlib import Path
here=Path(__file__).resolve().parent
for name in ['tor-client','tor-server']:
 (here/name).mkdir(exist_ok=True); (here/name).chmod(0o700)
client=[f'DataDirectory "{here / "tor-client"}"','SocksPort 127.0.0.1:19050','Log notice stdout','AvoidDiskWrites 1']
server=[f'DataDirectory "{here / "tor-server"}"','SocksPort 0','Log notice stdout','AvoidDiskWrites 1']
for i in range(14): server += [f'HiddenServiceDir "{here / "tor-server" / ("hs"+str(i))}"',f'HiddenServicePort 80 127.0.0.1:{23250+i}']
for name,lines in [('client',client),('server',server)]: (here/(name+'.torrc')).write_text('\n'.join(lines)+'\n')
print('Start tor -f server.torrc and tor -f client.torrc in separate terminals.')
