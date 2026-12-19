"""Use temporary device state and loopback only. No real UI, touch or display."""
import asyncio
import importlib.util
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

DEVICE = Path(__file__).resolve().parents[1]/'device'
sys.path.insert(0, str(DEVICE))
import watchdog as wd


class BootTests(unittest.TestCase):
  def test_identity_lock_and_reboot(self):
    with tempfile.TemporaryDirectory() as tmp:
      state = Path(tmp)/'state'
      with wd.prepare(state):
        self.assertIsNone(wd.prepare(state))
        wd.credentials(state)
        before = {f:f.read_bytes() for f in state.iterdir()}
      with wd.prepare(state):
        wd.credentials(state)
        self.assertEqual(before, {f:f.read_bytes() for f in state.iterdir()})
        self.assertEqual(state.stat().st_mode & 0o777, 0o700)

  def test_hardware_and_hook(self):
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      with patch.object(wd, 'MODEL', root/'model'), patch.object(wd, 'UI', root):
        for model in ['tici', 'tizi', 'mici']:
          wd.MODEL.write_text('comma '+model+'\0')
          self.assertEqual(wd.supported(), model != 'mici')
        self.assertFalse(wd.integrated())
        shutil.copy(DEVICE/'c3mirror_hook.py', root)
        (root/'application.py').write_text('mirror.tick(app, events)')
        self.assertTrue(wd.integrated())

  def test_legacy_owner_and_disable(self):
    with tempfile.TemporaryDirectory() as tmp:
      state = Path(tmp)
      with patch.object(wd, 'serving', return_value=True), patch.object(wd, 'credentials') as creds, \
           patch.object(wd.time, 'sleep', side_effect=lambda _: (state/'disabled').touch()):
        wd.supervise(state)
        creds.assert_not_called()


@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ('aiohttp','numpy','av','cv2')), 'requires streaming dependencies')
class LoopbackTests(unittest.IsolatedAsyncioTestCase):
  async def test_stream_restart(self):
    import aiohttp
    import av
    import hashlib
    import ssl
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
      # Replace only the fixture paths, platform probes and listener in a disposable copy.
      for src in DEVICE.glob('*.py'):
        s = src.read_text().replace('/dev/shm/c3mirror', str(root/'ipc')).replace('/data/c3mirror', str(root/'state'))
        s = s.replace('0.0.0.0', '127.0.0.1').replace('8743',str(port))
        if src.name == 'watchdog.py':
          s = s.replace('not supported()', 'False').replace('control = integrated()', 'control = True')
          s = s.replace('binary = scanout(state)', 'binary = None').replace("shutil.which('avahi-publish')", 'False')
        if src.name == 'server.py':
          s = s.replace('/sys/class/backlight', str(root/'fake'))
        (root/src.name).write_text(s)
      proc = subprocess.Popen([sys.executable,'-Bu',root/'watchdog.py'],env=dict(os.environ,C3_TEST='1'))
      try:
        async with aiohttp.ClientSession() as client:
          pin = None
          for i in range(2):
            for _ in range(200):
              try:
                with socket.create_connection(('127.0.0.1',port), timeout=.1):
                  break
              except OSError:
                await asyncio.sleep(.1)
            else:
              self.fail('No listener')
            digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert((root/'state/cert.pem').read_text())).digest()
            pin = pin or digest
            self.assertEqual(digest,pin)
            url=f'https://127.0.0.1:{port}'
            async with client.get(url+'/preview',ssl=aiohttp.Fingerprint(pin)) as res:
              self.assertEqual(res.status,401)
            async with client.ws_connect(url+'/stream?q=0&id=one',ssl=aiohttp.Fingerprint(pin)) as ws:
              self.assertTrue((await ws.receive_str(timeout=5)).startswith('view:'))
              with self.assertRaises(aiohttp.WSServerHandshakeError) as err:
                await client.ws_connect(url+'/stream?id=two',ssl=aiohttp.Fingerprint(pin))
              self.assertEqual(err.exception.status,409)
              decoder=av.CodecContext.create('h264','r')
              for _ in range(50):
                msg=await ws.receive(timeout=5)
                if msg.type == aiohttp.WSMsgType.BINARY:
                  frames=decoder.decode(av.Packet(msg.data[6:]))
                  if frames:
                    self.assertEqual((frames[0].width,frames[0].height),(1024,512))
                    break
              else:
                self.fail('No decoded H.264 frames')
            if not i:
              os.kill(int((root/'state/server.pid').read_text()),9)
              await asyncio.sleep(.5)
      finally:
        wd.stop(proc)
