"""Opt-in asynchronous startup on AGNOS. No changes to the read-only OS."""
from pathlib import Path
import os
import sys
import shutil
import subprocess
here=Path(__file__).resolve().parent
target=Path('/data/continue.sh')
backup=here/'continue.original'
launch='''# C3 Mirror optional service
if [ -x /data/c3mirror/autostart.sh ]; then
  /data/c3mirror/autostart.sh </dev/null >/dev/null 2>&1 &
fi
'''
def atomic(data):
  tmp=target.with_name('.continue.c3mirror.tmp')
  with tmp.open('x') as f:
    f.write(data)
  tmp.chmod(target.stat().st_mode & 0o777)
  subprocess.run(['bash','-n',str(tmp)],check=True)
  os.replace(tmp,target)
original=target.read_text()
if sys.argv[1]=='enable':
  if launch not in original:
    if original.strip()!='#!/usr/bin/env bash\n\ncd /data/openpilot\nexec ./launch_openpilot.sh':
      raise SystemExit('Unexpected launcher, preserved')
    if not backup.exists():
      shutil.copy2(target,backup)
    atomic(original.replace('cd /data/openpilot',launch+'cd /data/openpilot'))
elif sys.argv[1]=='disable' and launch in original:
  atomic(original.replace(launch,''))
