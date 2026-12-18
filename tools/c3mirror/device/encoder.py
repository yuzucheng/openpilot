"""Hardware QCOM V4L2 H.264 encoder with zero-latency Annex B output and software fallback."""
import ctypes as c
from fractions import Fraction
import time

import numpy as np

P, I, U, S = c.c_void_p, c.c_int, c.c_uint64, c.c_size_t
CB = c.CFUNCTYPE(None, P, S, c.c_uint32, U, I, I, P)
LIB = '/data/openpilot/openpilot/system/loggerd/libcluster_h264_encoder_bridge.so'
DEV = b'/dev/v4l/by-path/platform-aa00000.qcom_vidc-video-index1'


class Encoder:
  def __init__(self, w, h, fps):
    self.size = w, h, fps
    self.handle = None
    self.config = b''
    self.output = []
    self.cb = CB(self.receive)
    lib = c.CDLL(LIB)
    def bind(name, result, *types):
      fn = getattr(lib, 'cluster_h264_encoder_bridge_' + name)
      fn.argtypes, fn.restype = types, result
      return fn
    create = bind('create', P, I, I, I, I, I, c.c_char_p, I, I, I)
    start = bind('open', I, P)
    self.submit = bind('encode_nv12_active', I, P, P, S, U, CB, P)
    self.destroy = bind('destroy', None, P)
    bitrate = {1024: 2400000, 1280: 5000000, 1920: 9000000}[w]
    self.handle = create(w, h, fps, bitrate, fps, DEV, 2, 0, 0)
    if not self.handle or start(self.handle) != 0:
      self.close()
      raise RuntimeError('encoder unavailable')

  def receive(self, ptr, n, flags, ts, config, key, opaque):
    data = c.string_at(ptr, n)
    if config:
      self.config = data
    elif data:
      self.output.append(((self.config if key else b'') + data, bool(key)))

  def encode_raw(self, img):
    w, h, _ = self.size
    if img.ndim == 2:
      nv = np.ascontiguousarray(img)
    else:
      import cv2
      yuv = cv2.cvtColor(img, cv2.COLOR_RGBA2YUV_I420).reshape(-1)
      n = w * h
      nv = np.empty_like(yuv)
      nv[:n] = yuv[:n]
      nv[n::2] = yuv[n:n + n // 4]
      nv[n + 1::2] = yuv[n + n // 4:]
    if self.submit(self.handle, nv.ctypes.data, nv.size, time.monotonic_ns() // 1000, self.cb, None):
      raise RuntimeError('encode failed')
    if self.output:
      return self.output.pop(0)
    return None

  def encode(self, rgba):
    res = self.encode_raw(rgba)
    if not res:
      return None
    import av
    pkt = av.Packet(res[0])
    pkt.pts = pkt.dts = time.monotonic_ns() * 9 // 100000
    pkt.time_base = Fraction(1, 90000)
    return pkt

  def close(self):
    if self.handle:
      self.destroy(self.handle)
      self.handle = None


class SoftEncoder:
  """Zero-latency libx264 Annex B fallback when hardware V4L2 encoder is unavailable."""
  def __init__(self, w, h, fps):
    import av
    self.size = w, h, fps
    self.ctx = av.CodecContext.create('libx264', 'w')
    self.ctx.width, self.ctx.height = w, h
    self.ctx.pix_fmt = 'yuv420p'
    self.ctx.time_base = Fraction(1, fps)
    self.ctx.framerate = Fraction(fps, 1)
    self.ctx.bit_rate = {1024: 1400000, 1280: 2500000, 1920: 4500000}.get(w, 1600000)
    self.ctx.options = {'preset': 'ultrafast', 'tune': 'zerolatency', 'g': str(fps), 'repeat-headers': '1'}
    self.ctx.open()
    self.pts = 0

  def encode_raw(self, img):
    import av
    frame = av.VideoFrame.from_ndarray(img, format='nv12' if img.ndim == 2 else 'rgba').reformat(format='yuv420p')
    frame.pts = self.pts
    self.pts += 1
    out = b''.join(bytes(p) for p in self.ctx.encode(frame))
    if not out:
      return None
    is_key = (self.pts - 1) % self.size[2] == 0
    return out, is_key

  def close(self):
    if self.ctx:
      try:
        self.ctx.close()
      except Exception:
        pass
      self.ctx = None
