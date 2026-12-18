"""Zero-dependency C3 audio stream mirror driven by openpilot soundd events."""
import os
import time
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 48000
CHUNK_SAMPLES = 960  # 20 ms at 48 kHz mono s16le (1920 bytes)


def _detect_prefix():
  shm = Path('/dev/shm')
  opsim_q = shm / 'msgq_opsim' / 'msgq_selfdriveState'
  real_q = shm / 'msgq_selfdriveState'
  now = time.time()
  if opsim_q.exists():
    opsim_t = opsim_q.stat().st_mtime
    real_t = real_q.stat().st_mtime if real_q.exists() else 0.0
    if opsim_t > real_t and (now - opsim_t) < 15:
      return 'opsim'
  return ''


def _resample_i16(samples: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
  if src_rate == dst_rate or len(samples) == 0:
    return samples.astype(np.float32)
  out_len = max(1, int(round(len(samples) * dst_rate / src_rate)))
  xp = np.linspace(0.0, len(samples) - 1, num=len(samples), dtype=np.float64)
  x = np.linspace(0.0, len(samples) - 1, num=out_len, dtype=np.float64)
  return np.interp(x, xp, samples.astype(np.float64)).astype(np.float32)


class AudioMirror:
  """Mirrors openpilot soundd alerts & Carrot voice countdowns as 48kHz mono s16le PCM."""
  def __init__(self):
    self.ready = False
    self.prefix = None
    self.sm = None
    self.params = None
    self.lang = ''
    self.next_lang_check = 0.0
    self.sounds = {}
    self.sound_list = {}
    self.none_alert = 0
    self.current_alert = 0
    self.current_alert_type = ''
    self.current_frame = 0
    self.carrot_countdown = 0
    self.volume_adjust = 1.0
    self.last_msg = 0.0
    self._soundd_mod = None
    self._init_openpilot()

  def _init_openpilot(self):
    try:
      from openpilot.selfdrive.ui import soundd as sd_mod
      from openpilot.common.params import Params
      self._soundd_mod = sd_mod
      self.sound_list = sd_mod.sound_list
      self.none_alert = sd_mod.AudibleAlert.none
      self.current_alert = self.none_alert
      self.params = Params()
      self._load_sounds()
      self._open_submaster(_detect_prefix())
      self.ready = True
    except Exception as exc:
      print('Audio mirror unavailable:', exc, flush=True)
      self.ready = False

  def _open_submaster(self, prefix: str):
    from openpilot.cereal import messaging
    old = os.environ.get('OPENPILOT_PREFIX')
    try:
      if prefix:
        os.environ['OPENPILOT_PREFIX'] = prefix
      else:
        os.environ.pop('OPENPILOT_PREFIX', None)
      self.sm = messaging.SubMaster(['selfdriveState', 'carrotMan', 'carState'])
      self.prefix = prefix
      self.last_msg = time.monotonic()
    finally:
      if old is None:
        os.environ.pop('OPENPILOT_PREFIX', None)
      else:
        os.environ['OPENPILOT_PREFIX'] = old

  def _load_sounds(self):
    sd_mod = self._soundd_mod
    self.lang = sd_mod.read_sound_language_setting(self.params)
    base = Path(sd_mod.BASEDIR) / 'openpilot' / 'selfdrive' / 'assets'
    sound_dir = str(base / sd_mod.sound_asset_dir_for_language(self.lang))
    fallback_dir = str(base / 'sounds_eng')
    loaded = {}
    for alert, (filename, _loops, vol) in self.sound_list.items():
      try:
        path = sd_mod.resolve_sound_path(sound_dir, fallback_dir, filename)
        with wave.open(path, 'r') as wf:
          rate = wf.getframerate()
          ch = wf.getnchannels()
          raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16)
        if ch == 2:
          arr = ((arr[0::2].astype(np.int32) + arr[1::2].astype(np.int32)) // 2).astype(np.int16)
        res = _resample_i16(arr, rate, SAMPLE_RATE) * float(vol)
        loaded[alert] = np.clip(res, -32767.0, 32767.0).astype(np.float32)
      except Exception:
        continue
    self.sounds = loaded

  def _update_alert(self, new_alert, alert_type=''):
    if new_alert != self.none_alert and new_alert not in self.sounds:
      new_alert = self.none_alert
    done = (
      self.current_alert == self.none_alert
      or self.current_alert not in self.sounds
      or self.current_frame >= len(self.sounds[self.current_alert])
    )
    if self.current_alert != new_alert and (new_alert != self.none_alert or done):
      self.current_alert = new_alert
      self.current_frame = 0
      self.current_alert_type = alert_type
    elif self.current_alert == new_alert:
      self.current_alert_type = alert_type

  def poll_chunk(self):
    """Return 20 ms 48kHz mono s16le bytes if audio is playing, else None."""
    if not self.ready:
      return None
    now = time.monotonic()
    if now >= self.next_lang_check:
      self.next_lang_check = now + 2.0
      try:
        lang = self._soundd_mod.read_sound_language_setting(self.params)
        if lang != self.lang:
          self._load_sounds()
          self.current_frame = 0
        adj = self.params.get_int('SoundVolumeAdjust')
        self.volume_adjust = max(0.3, min(1.2, (adj / 100.0) if adj > 0 else 0.85))
      except Exception:
        pass
      if now - self.last_msg > 6.0:
        want = _detect_prefix()
        if want != self.prefix:
          try:
            self._open_submaster(want)
          except Exception:
            pass

    self.sm.update(0)
    if self.sm.updated['selfdriveState'] or self.sm.updated['carrotMan']:
      self.last_msg = now
      new_alert = self.sm['selfdriveState'].alertSound.raw
      alert_type = self.sm['selfdriveState'].alertType if new_alert != self.none_alert else ''
      if new_alert == self.none_alert:
        cd = self.sm['carrotMan'].leftSec
        if self.carrot_countdown != cd:
          self.carrot_countdown = cd
          if cd == 0:
            new_alert = self._soundd_mod.AudibleAlert.longDisengaged
          elif 0 < cd <= 10:
            new_alert = getattr(self._soundd_mod.AudibleAlert, f'audio{cd}', self.none_alert)
          elif cd == 11:
            new_alert = self._soundd_mod.AudibleAlert.promptDistracted
      self._update_alert(new_alert, alert_type)

    if self.current_alert == self.none_alert or self.current_alert not in self.sounds:
      return None

    data = self.sounds[self.current_alert]
    num_loops = self.sound_list[self.current_alert][1]
    out = np.zeros(CHUNK_SAMPLES, dtype=np.float32)
    written = 0
    while written < CHUNK_SAMPLES:
      loops = self.current_frame // len(data)
      if num_loops is not None and loops >= num_loops:
        break
      pos = self.current_frame % len(data)
      take = min(len(data) - pos, CHUNK_SAMPLES - written)
      out[written:written + take] = data[pos:pos + take]
      written += take
      self.current_frame += take

    if written == 0:
      return None
    gain = self._soundd_mod.dm_warning_volume(self.current_alert, self.current_alert_type, self.volume_adjust)
    pcm = np.clip(out * float(gain), -32767.0, 32767.0).astype('<i2')
    return pcm.tobytes()
