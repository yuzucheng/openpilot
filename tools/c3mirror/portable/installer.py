"""One-time owner installation on parked AGNOS C3 devices. Never patch the fork."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

STATE = Path('/data/c3mirror')
CP = Path('/data/openpilot')
PYTHON = Path('/usr/local/venv/bin/python')
FILES = ('watchdog.py','server.py','display.py','audio.py','encoder.py','scanout.c',
         'c3mirror_hook.py','boot.py','autostart.sh')


def main():
  if sys.argv[1:] != ['install']:
    raise SystemExit('Run python3 C3Mirror-Portable.pyz install on a parked C3. See README first.')
  if not Path('/AGNOS').is_file() or not Path('/TICI').is_file():
    raise SystemExit('Requires AGNOS on comma three / three X')
  if any((Path('/data/params/d')/p).read_text().strip() != expected
         for p, expected in [('IsOffroad','1'), ('IsOnroad','0')]):
    raise SystemExit('Park and power down the ignition first.')
  if 'tools/c3mirror/device/watchdog.py' in (CP/'launch_chffrplus.sh').read_text():
    raise SystemExit('Already bundled. No installation required.')
  if STATE.exists() or STATE.is_symlink():
    raise SystemExit('Existing C3 Mirror directory preserved. No changes made.')
  os.umask(0o077)
  os.environ['PYTHONPATH'] = f'{CP}/pydeps:{CP}'
  with tempfile.TemporaryDirectory(dir=STATE.parent) as tmp:
    work = Path(tmp)/'c3mirror'
    work.mkdir()
    with zipfile.ZipFile(sys.argv[0]) as archive:
      for name in FILES:
        (work/name).write_bytes(archive.read(name))
    (work/'autostart.sh').chmod(0o700)
    subprocess.run([PYTHON, '-B', '-c', """
import aiohttp, numpy, av, watchdog as wd
from pathlib import Path
import shutil
if not wd.supported() or wd.serving() or not shutil.which('openssl'):
  raise SystemExit('Unsupported model, busy port or missing OpenSSL')
if not wd.integrated():
  if not wd.scanout(Path.cwd()):
    raise SystemExit('Direct screen capture unavailable')
  av.CodecContext.create('libx264','w')
  print('No compatible UI hook. View-only mode.')
wd.credentials(Path.cwd())
"""], cwd=work, check=True)
    work.rename(STATE)
    try:
      subprocess.run([PYTHON,'-B','boot.py','enable'],cwd=STATE,check=True)
    except subprocess.CalledProcessError:
      STATE.rename(work)
      raise
  print('Installed. Restart while parked. To disable run python3 /data/c3mirror/boot.py disable and reboot.')


if __name__ == '__main__':
  main()
