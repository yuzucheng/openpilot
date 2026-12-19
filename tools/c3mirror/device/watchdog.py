"""Run the bundled server independently of driving process health checks."""
import fcntl
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import traceback

HERE = Path(__file__).resolve().parent
STATE = Path('/data/c3mirror')
UI = Path('/data/openpilot/openpilot/system/ui/lib')
MODEL = Path('/sys/firmware/devicetree/base/model')


def supported():
  return MODEL.read_text().strip('\0\n').split('comma ')[-1] in ('tici', 'tizi')


def integrated():
  try:
    return ((UI/'c3mirror_hook.py').read_bytes() == (HERE/'c3mirror_hook.py').read_bytes()
            and 'mirror.tick(' in (UI/'application.py').read_text())
  except OSError:
    return False


def prepare(state):
  state.mkdir(mode=0o700, exist_ok=True)
  if state.is_symlink() or state.stat().st_uid != os.getuid():
    raise PermissionError('Unsafe C3 Mirror directory')
  state.chmod(0o700)
  lock = (state/'watchdog.lock').open('a')
  try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
  except BlockingIOError:
    lock.close()
    return None
  return lock


def credentials(state):
  # Reuse the identity of an existing manual installation across branch updates.
  key, cert, private = (state/n for n in ('key', 'cert.pem', 'private.pem'))
  with tempfile.TemporaryDirectory(dir=state) as tmp:
    tmp = Path(tmp)
    if not key.exists():
      (tmp/'key').write_text(secrets.token_hex(10)+'\n')
      (tmp/'key').replace(key)
    if cert.exists():
      if not private.exists():
        raise RuntimeError('Existing certificate has no private key')
      return
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                    '-keyout', tmp/'private.pem', '-out', tmp/'cert.pem', '-days', '3650',
                    '-subj', '/CN=C3Mirror'], check=True, timeout=30)
    (tmp/'private.pem').replace(private)
    (tmp/'cert.pem').replace(cert)


def scanout(state):
  # The bundled UI also supports rendering without DRM headers or sudo.
  if not Path('/dev/dri/card0').exists() or not shutil.which('sudo'):
    return None
  source = HERE/'scanout.c'
  binary = state/'scanout-bundled'
  digest = hashlib.sha256(source.read_bytes()).hexdigest()
  stamp = state/'scanout.sha256'
  if os.access(binary, os.X_OK) and stamp.is_file() and stamp.read_text() == digest:
    return binary
  try:
    with tempfile.TemporaryDirectory(dir=state) as tmp:
      output = Path(tmp)/'scanout'
      subprocess.run(['gcc', '-O3', '-march=native', '-I/usr/include/libdrm', source,
                      '-ldrm', '-o', output], check=True, timeout=45)
      output.replace(binary)
      stamp.write_text(digest)
    return binary
  except (OSError, subprocess.SubprocessError):
    print('DRM build unavailable, using UI capture')
    return None


def stop(proc):
  if proc is not None and proc.poll() is None:
    proc.terminate()
    try:
      proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
      proc.kill()
      proc.wait()


def serving():
  try:
    with socket.create_connection(('127.0.0.1', 8743), timeout=1):
      return True
  except OSError:
    return False


def supervise(state):
  publisher = server = None
  retry = 2
  try:
    while not (state/'disabled').exists():
      if serving():  # Legacy continue.sh or another owner of the port.
        time.sleep(10)
        continue
      try:
        credentials(state)
        binary = scanout(state)
        control = integrated()
        if not control and not binary:
          raise RuntimeError('This UI has no mirror hook and direct DRM capture is unavailable')
        env = dict(os.environ, C3_STATE=str(state), C3_INPUT=str(int(control)), C3_DIRECT=str(int(bool(binary))),
                   C3_SCANOUT=str(binary or ''), PYTHONDONTWRITEBYTECODE='1')
        print('Starting C3 Mirror on 8743, capture:', 'DRM' if binary else 'UI')
        started = time.monotonic()
        server = subprocess.Popen([sys.executable, '-u', HERE/'server.py'], cwd=HERE, env=env)
        next_publish = 0
        while server.poll() is None:
          if (state/'disabled').exists():
            return
          if time.monotonic() >= next_publish and (publisher is None or publisher.poll() is not None):
            next_publish = time.monotonic()+15
            if not serving():
              next_publish = time.monotonic()+1
            elif shutil.which('avahi-publish'):
              try:
                publisher = subprocess.Popen(['avahi-publish', '-s', 'C3 Mirror '+socket.gethostname(),
                                              '_c3mirror._tcp', '8743'])
              except OSError:
                traceback.print_exc()
          time.sleep(1)
        print('C3 Mirror exited:', server.returncode)
        if time.monotonic()-started > 60:
          retry = 2
      except (OSError, RuntimeError, subprocess.SubprocessError):
        traceback.print_exc()
      stop(publisher)
      stop(server)
      time.sleep(retry)
      retry = min(60, retry*2)
  finally:
    stop(publisher)
    stop(server)


def main():
  if not supported() or (STATE/'disabled').exists():
    return
  os.umask(0o077)
  lock = prepare(STATE)
  if lock is None:
    return
  with lock:
    def shutdown(*_):
      raise SystemExit(0)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
      signal.signal(sig, shutdown)
    # Give an explicitly installed legacy launcher first use of its own state.
    launcher = Path('/data/continue.sh')
    if HERE != STATE and (STATE/'autostart.sh').exists() and launcher.exists() and '/data/c3mirror/autostart.sh' in launcher.read_text():
      time.sleep(12)
    supervise(STATE)


if __name__ == '__main__':
  main()
