"""Zero-copy DRM scanout reader for C3. Only scanout runs privileged."""

import mmap
import os
import struct
import subprocess
import time
from pathlib import Path

from c3mirror_hook import ROOT, CAPACITY, HEADER, SIZES


def read_exact(fd, view):
  got = 0
  total = len(view)
  while got < total:
    n = os.readv(fd, [view[got:]])
    if n <= 0:
      return False
    got += n
  return True


def main():
  parent = os.getppid()
  proc = None
  seq = 0
  last = 0.0
  sample_at = 0.0
  temp = 0
  zones = [p.parent/'temp' for p in Path('/sys/class/thermal').glob('thermal_zone*/type')
           if p.read_text().strip() in ('silv-virt-max-step','gold-virt-max-step','gpu-virt-max-step')]
  brightness = Path('/sys/class/backlight/panel0-backlight/brightness')
  bl_power = Path('/sys/class/backlight/panel0-backlight/bl_power')
  with (ROOT/'frames').open('r+b') as fd:
    buf = mmap.mmap(fd.fileno(), CAPACITY)
    mv = memoryview(buf)
    try:
      while os.getppid() == parent:
        now = time.monotonic()
        stamp, mode, _ = struct.unpack_from('<dII', buf, 32)
        mirror_off = buf[60] == 1
        if now >= sample_at:
          temp = max((int(p.read_text()) for p in zones), default=0)
          sample_at = now + 2
        if temp >= 76000:
          mode = 0
        if temp >= 84000 or not 0 <= now - stamp < 1 or mode >= len(SIZES) or (
            not mirror_off and brightness.exists() and brightness.read_text().strip() == '0'):
          if proc:
            proc.stdin.close()
            proc.wait()
            proc = None
          time.sleep(.2)
          continue
        if mirror_off:
          try:
            if bl_power.exists() and bl_power.read_text().strip() != '4':
              bl_power.write_text('4')
            if brightness.exists() and brightness.read_text().strip() != '0':
              brightness.write_text('0')
          except OSError:
            pass
        w, h, fps = SIZES[mode]
        wait = (1.0 / fps) - (now - last)
        if wait > 0:
          time.sleep(wait)
        if not proc:
          proc = subprocess.Popen(['sudo', '-n', os.getenv('C3_SCANOUT') or str(Path(__file__).resolve().with_name('scanout'))],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
        last = time.monotonic()
        proc.stdin.write(str(mode).encode())
        seq += 2
        nbytes = w * h * 3 // 2
        struct.pack_into('<Q', buf, 0, seq - 1)
        if not read_exact(proc.stdout.fileno(), mv[64:64 + nbytes]):
          proc.wait()
          proc = None
          time.sleep(.5)
          continue
        HEADER.pack_into(buf, 0, seq - 1, last, w, h, fps)
        struct.pack_into('<Q', buf, 0, seq)
    finally:
      mv.release()
      if proc:
        proc.stdin.close()
        proc.wait()


if __name__ == '__main__':
  main()
