import asyncio
import base64
import fcntl
import hashlib
import hmac
import ipaddress
import mmap
import os
import socket
import ssl
import struct
import time
from fractions import Fraction
from pathlib import Path

import numpy as np
from aiohttp import web, WSMsgType

from c3mirror_hook import ROOT, HEADER, CAPACITY, SIZES
from encoder import Encoder, SoftEncoder
from audio import AudioMirror, SAMPLE_RATE as AUDIO_RATE

HERE = Path(__file__).resolve().parent
STATE = Path(os.getenv('C3_STATE', HERE))
DIRECT = os.getenv('C3_DIRECT', '1') == '1'
INPUT = os.getenv('C3_INPUT') == '1'
TEST = os.getenv('C3_TEST') == '1'
if TEST:
  DIRECT = False
PORT = 8743
KEY = (STATE / 'key').read_text().strip()
assert len(KEY) >= 16
AUTH = 'Basic ' + base64.b64encode(('c3:' + KEY).encode()).decode()

BL_DIR = Path('/sys/class/backlight/panel0-backlight')
BL_BRIGHT = BL_DIR / 'brightness'
BL_POWER = BL_DIR / 'bl_power'
saved_brightness = None

session = None
lock = asyncio.Lock()
sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
sock.setblocking(False)
pending = False
next_request = 0.0
clients = STATE / 'clients'
buf = None
fd = None
reader = None
audio_feed = None


def set_screen_off(off: bool):
  global saved_brightness
  if not INPUT:
    return
  if buf is not None:
    buf[60] = 1 if off else 0
  if not BL_DIR.exists():
    return
  try:
    if off:
      if saved_brightness is None and BL_BRIGHT.exists():
        cur = BL_BRIGHT.read_text().strip()
        if cur.isdigit() and int(cur) > 0:
          saved_brightness = cur
      if BL_BRIGHT.exists():
        BL_BRIGHT.write_text('0')
      if BL_POWER.exists():
        BL_POWER.write_text('4')
    else:
      if BL_POWER.exists():
        BL_POWER.write_text('0')
      if BL_BRIGHT.exists():
        restore = saved_brightness or '512'
        BL_BRIGHT.write_text(restore)
      saved_brightness = None
  except OSError:
    pass


def touch(msg):
  try:
    k, x, y = msg.split(',')
    k, x, y = int(k), float(x), float(y)
    if k in (0, 1, 2, 3) and 0 <= x < 1 and 0 <= y < 1:
      sock.sendto(struct.pack('<dBff', time.monotonic(), k, x, y), str(ROOT / 'input'))
  except (ValueError, OSError, OverflowError):
    pass


def read_frame(last_seq, mode):
  now = time.monotonic()
  if TEST:
    import cv2
    w, h, fps = SIZES[mode]
    if now - last_seq < 1.0 / fps:
      return None, last_seq
    img = np.full((h, w, 4), (12, 34, 54, 255), np.uint8)
    cv2.putText(img, 'C3 MIRROR   /   FAST', (55, h // 2), 0, 1.5, (60, 235, 185, 255), 3)
    cv2.putText(img, f'{now:.2f}', (55, h // 2 + 65), 0, 1, (255, 255, 255, 255), 2)
    cv2.circle(img, (int(now * 240) % w, h - 40), 18, (255, 180, 70, 255), -1)
    return (img, w, h, fps), now
  seq, stamp, w, h, fps = HEADER.unpack_from(buf)
  if seq % 2 or not seq or last_seq == seq or not 0 <= now - stamp < .4 or (w, h, fps) not in SIZES:
    return None, last_seq
  nbytes = w * h * 3 // 2 if DIRECT else w * h * 4
  raw = buf[64:64 + nbytes]
  if struct.unpack_from('<Q', buf)[0] == seq:
    arr = np.frombuffer(raw, np.uint8).reshape((h * 3 // 2, w) if DIRECT else (h, w, 4))
    return (arr, w, h, fps), seq
  return None, last_seq


def status_text(control_ok):
  seq, ts, *_ = HEADER.unpack_from(buf)
  fresh = TEST or (seq and 0 <= time.monotonic() - ts < .5)
  off = '1' if buf[60] == 1 else '0'
  if not fresh:
    return 'sleep::' + off, False
  if control_ok and buf[52] and not TEST and INPUT:
    label = 'menu:' if buf[52] == 2 else 'touch:'
    return f'{label}{time.monotonic_ns()}:{off}', True
  return 'view::' + off, False


class StreamSession:
  """Ultra-low-latency direct TLS WebSocket H.264 stream session."""
  def __init__(self, ws, mode, client_id):
    self.ws = ws
    self.mode = mode
    self.client_id = client_id
    self.hardware = not TEST
    self.audio_on = True
    self.encoder = None
    self.control = False
    self.closed = False
    self.last_seq = 0
    self.missing = 0
    self.worker = asyncio.Lock()
    self.tasks = []

  def alive(self):
    return not self.closed and not self.ws.closed

  def _encode(self, img, w, h, fps):
    size = (w, h, fps)
    if self.hardware:
      try:
        if not isinstance(self.encoder, Encoder) or self.encoder.size != size:
          self._release_encoder()
          self.encoder = Encoder(w, h, fps)
        res = self.encoder.encode_raw(img)
        self.missing = 0 if res else self.missing + 1
        if self.missing > 15:
          raise RuntimeError('no output')
        return res
      except Exception as exc:
        print('Hardware fallback:', exc, flush=True)
        self._release_encoder()
        self.hardware = False
        self.mode = 0
        return None
    if not isinstance(self.encoder, SoftEncoder) or self.encoder.size != size:
      self._release_encoder()
      self.encoder = SoftEncoder(w, h, fps)
    return self.encoder.encode_raw(img)

  def _release_encoder(self):
    if self.encoder:
      self.encoder.close()
      self.encoder = None

  def _beat(self):
    struct.pack_into('<dII', buf, 32, time.monotonic(), self.mode, int(INPUT and not self.closed))
    if TEST:
      buf[52] = 0

  async def _send_status(self):
    msg, ctrl = status_text(not self.closed)
    self.control = ctrl
    if not self.ws.closed:
      await self.ws.send_str(msg)

  async def _video_loop(self):
    transport = self.ws._req.transport
    need_key = True
    while self.alive():
      frame, self.last_seq = read_frame(self.last_seq, self.mode)
      if frame is None:
        await asyncio.sleep(.002)
        continue
      img, w, h, fps = frame
      async with self.worker:
        res = await asyncio.to_thread(self._encode, img, w, h, fps)
      if not res or not self.alive():
        continue
      nalu, is_key = res
      if transport and transport.get_write_buffer_size() > 131072 and not is_key:
        need_key = True
        continue
      if need_key and not is_key:
        continue
      if is_key:
        need_key = False
      pkt = struct.pack('>BBHH', 1, 1 if is_key else 0, w, h) + nalu
      try:
        await self.ws.send_bytes(pkt)
      except Exception:
        break

  async def _audio_loop(self):
    if TEST or audio_feed is None or not audio_feed.ready:
      return
    next_t = time.monotonic()
    hdr = struct.pack('>BBH', 2, 1, AUDIO_RATE)
    while self.alive():
      if self.audio_on:
        pcm = audio_feed.poll_chunk()
        if pcm:
          try:
            await self.ws.send_bytes(hdr + pcm)
          except Exception:
            break
      next_t += .02
      delay = next_t - time.monotonic()
      if delay > 0:
        await asyncio.sleep(delay)
      else:
        next_t = time.monotonic()

  async def _pulse_loop(self):
    while self.alive():
      self._beat()
      try:
        await self._send_status()
      except Exception:
        break
      await asyncio.sleep(.2)

  async def run(self):
    self._beat()
    await self._send_status()
    self.tasks = [
      asyncio.create_task(self._video_loop()),
      asyncio.create_task(self._audio_loop()),
      asyncio.create_task(self._pulse_loop()),
    ]
    try:
      async for msg in self.ws:
        if msg.type == WSMsgType.TEXT:
          text = msg.data
          if text == 'screen:0':
            set_screen_off(True)
            await self._send_status()
          elif text == 'screen:1':
            set_screen_off(False)
            await self._send_status()
          elif text == 'audio:0':
            self.audio_on = False
          elif text == 'audio:1':
            self.audio_on = True
          elif text.startswith('quality:'):
            q = {'0': 0, '1': 1, '2': 2}.get(text[8:])
            if q is not None:
              self.mode = q
              self._beat()
          elif self.control and len(text) < 64:
            stamp, _, event = text.partition(':')
            if stamp.isascii() and stamp.isdigit() and 0 <= time.monotonic_ns() - int(stamp) < 450000000:
              touch(event)
        elif msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
          break
    finally:
      await self.close()

  async def close(self):
    if self.closed:
      return
    self.closed = True
    set_screen_off(False)
    touch('3,0,0')
    for t in self.tasks:
      t.cancel()
    for t in self.tasks:
      try:
        await t
      except BaseException:
        pass
    self.tasks.clear()
    if not self.ws.closed:
      try:
        await self.ws.close()
      except Exception:
        pass
    async with self.worker:
      self._release_encoder()


@web.middleware
async def auth(request, handler):
  if request.path == '/stream':
    ip = ipaddress.ip_address(request.remote)
    if ip.version != 4 or not (ip.is_private or ip.is_loopback):
      raise web.HTTPForbidden()
    return await handler(request)
  header = request.headers.get('Authorization', '').encode()
  digest = hashlib.sha256(header).hexdigest()
  if not hmac.compare_digest(header, AUTH.encode()) and not (clients / digest).is_file():
    raise web.HTTPUnauthorized(headers={'WWW-Authenticate': 'Basic realm="C3 Mirror"'})
  return await handler(request)


async def stream(req):
  global session
  mode = {'0': 0, '1': 1, '2': 2}.get(req.query.get('q'), 1)
  client_id = req.query.get('id', '')[:40]
  async with lock:
    if session and session.alive():
      if not client_id or client_id != session.client_id:
        raise web.HTTPConflict(text='Screen already connected')
      await session.close()
    ws = web.WebSocketResponse(autoping=True, heartbeat=2.5, max_msg_size=4096)
    await ws.prepare(req)
    sock_obj = req.transport.get_extra_info('socket') if req.transport else None
    if sock_obj is not None:
      try:
        sock_obj.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock_obj.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, 0x10)
      except OSError:
        pass
    cur = StreamSession(ws, mode, client_id)
    session = cur
  try:
    await cur.run()
  finally:
    async with lock:
      if session is cur:
        session = None
    await cur.close()
  return ws


async def preview(req):
  if session and session.alive():
    raise web.HTTPConflict(text='Android connected')
  import cv2
  response = web.StreamResponse(headers={'Content-Type': 'multipart/x-mixed-replace; boundary=c3', 'Cache-Control': 'no-store'})
  await response.prepare(req)
  last_seq = 0
  try:
    while not (session and session.alive()):
      struct.pack_into('<dII', buf, 32, time.monotonic(), 0, 0)
      frame, last_seq = read_frame(last_seq, 0)
      if frame is not None:
        img = cv2.cvtColor(frame[0], cv2.COLOR_YUV2BGR_NV12 if DIRECT else cv2.COLOR_RGBA2BGR)
        jpeg = cv2.imencode('.jpg', img, [1, 70])[1].tobytes()
        await asyncio.wait_for(response.write(b'--c3\r\nContent-Type: image/jpeg\r\n\r\n' + jpeg + b'\r\n'), 2)
      else:
        await response.write(b'\r\n')
      await asyncio.sleep(.08)
  except (ConnectionError, asyncio.TimeoutError):
    pass
  return response


async def cleanup(app):
  set_screen_off(False)
  if session:
    await session.close()
  if reader and reader.poll() is None:
    reader.terminate()
    reader.wait()
  if buf is not None:
    buf.close()
  sock.close()


def main():
  global fd, buf, reader, audio_feed
  os.umask(0o077)
  ROOT.mkdir(mode=0o700, exist_ok=True)
  if ROOT.is_symlink() or ROOT.stat().st_uid != os.getuid() or ROOT.stat().st_mode & 0o077:
    raise RuntimeError('unsafe ipc path')
  fd = (ROOT / 'frames').open('a+b')
  fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
  fd.truncate(CAPACITY)
  buf = mmap.mmap(fd.fileno(), CAPACITY)
  buf[:64] = bytes(64)
  buf[53] = int(not DIRECT and not TEST)
  audio_feed = None if TEST else AudioMirror()
  import subprocess, sys
  reader = subprocess.Popen([sys.executable, str(HERE / 'display.py')]) if DIRECT and not TEST else None
  (STATE / 'server.pid').write_text(str(os.getpid()))
  ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
  ctx.load_cert_chain(STATE / 'cert.pem', STATE / 'private.pem')
  app = web.Application(middlewares=[auth], client_max_size=65536)
  app.router.add_get('/stream', stream)
  app.router.add_get('/preview', preview)
  app.on_cleanup.append(cleanup)
  web.run_app(app, host='0.0.0.0', port=PORT, ssl_context=ctx, access_log=None)


if __name__ == '__main__':
  main()
