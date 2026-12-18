"""Upgrade only unchanged files owned by an existing v0.2 installation."""
from install import APP,HOOK,BASE,HERE,EXTRA,patched,write
from pathlib import Path
if Path('/data/params/d/IsOffroad').read_text().strip()!='1' or Path('/data/params/d/IsOnroad').read_text().strip()!='0':
  raise SystemExit('Not offroad')
backup=HERE/'backup'
updates={APP:patched((backup/'before'/APP).read_bytes()),HOOK:(HERE/'c3mirror_hook.py').read_bytes()}
for name in (HOOK,APP,*EXTRA):
  if (BASE/name).read_bytes()!=(backup/'after'/name).read_bytes():
    raise SystemExit('Preserved local changes: '+name)
for name,value in updates.items():
  compile(value,name,'exec')
for name in (HOOK,APP):
  write(BASE/name,updates[name])
  write(backup/'after'/name,updates[name])
