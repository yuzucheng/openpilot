"""Live external AMD eGPU telemetry (temperature, utilization, power, clock, inference time).

Polled opportunistically inside precompiled_worker.py *after* each frame is
published so it adds zero latency to modelV2 output. Written atomically to
/dev/shm for the onroad HUD badge and Settings -> eGPU panel.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

TELEMETRY_PATH = Path('/dev/shm/carrot-egpu-telemetry.json')
SCHEMA_VERSION = 1
POLL_INTERVAL_S = 2.0
SLOW_POLL_INTERVAL_S = 6.0
SLOW_READ_THRESHOLD_MS = 25.0
MAX_CONSECUTIVE_SMU_ERRORS = 3
STALE_SECONDS = 12.0
UI_CACHE_TTL_S = 0.5

_ui_cache: dict[str, Any] = {'at': -1e9, 'data': None}


def _safe_int(val: Any) -> int | None:
  try:
    v = int(val)
  except (TypeError, ValueError):
    return None
  return v


def _read_amd_smu_metrics(smu: Any) -> dict[str, Any] | None:
  """Read live AMD SMU metrics table (supports SMU 14.0.2 / gfx1200 and similar)."""
  smu_mod = getattr(smu, 'smu_mod', None)
  if smu_mod is None or not hasattr(smu, 'read_table'):
    return None
  table_id = getattr(smu_mod, 'TABLE_SMU_METRICS', None)
  if table_id is None:
    return None

  ext_type = getattr(smu_mod, 'SmuMetricsExternal_t', None)
  if ext_type is not None:
    ext = smu.read_table(ext_type, table_id)
    m = getattr(ext, 'SmuMetrics', ext)
  else:
    metrics_type = getattr(smu_mod, 'SmuMetrics_t', None)
    if metrics_type is None:
      return None
    m = smu.read_table(metrics_type, table_id)

  out: dict[str, Any] = {}
  temps = getattr(m, 'AvgTemperature', None)
  if temps is not None:
    for key, attr in (
      ('temp_edge_c', 'TEMP_EDGE'),
      ('temp_hotspot_c', 'TEMP_HOTSPOT'),
      ('temp_mem_c', 'TEMP_MEM'),
    ):
      idx = getattr(smu_mod, attr, None)
      if idx is not None and 0 <= idx < len(temps):
        val = _safe_int(temps[idx])
        if val is not None and 0 < val < 150:
          out[key] = val

  # GPU activity / utilization (%)
  for key, attr in (
    ('gpu_busy_pct', 'AverageGfxActivity'),
    ('gpu_busy_ma_pct', 'MovingAverageGfxActivity'),
    ('uclk_busy_pct', 'AverageUclkActivity'),
  ):
    val = _safe_int(getattr(m, attr, None))
    if val is not None:
      # Some SMU firmwares report 0..100, some 0..10000 (centi-percent).
      if val > 100 and val <= 10000:
        val = round(val / 100.0)
      if 0 <= val <= 100:
        out[key] = val

  # Power (Watts)
  for key, attr in (
    ('power_w', 'AverageSocketPower'),
    ('board_power_w', 'AverageTotalBoardPower'),
    ('power_ma_w', 'MovingAverageSocketPower'),
  ):
    val = _safe_int(getattr(m, attr, None))
    if val is not None and 0 <= val <= 1000:
      out[key] = val
  if out.get('power_w', 0) == 0 and out.get('board_power_w', 0) > 0:
    out['power_w'] = out['board_power_w']

  # Clocks (MHz)
  clk = _safe_int(getattr(m, 'AverageGfxclkFrequencyPostDs', None))
  if not clk:
    curr_clk = getattr(m, 'CurrClock', None)
    if curr_clk is not None and len(curr_clk) > 0:
      clk = _safe_int(curr_clk[0])
  if clk is not None and 0 < clk < 10000:
    out['gfx_clk_mhz'] = clk

  # Fan
  fan_rpm = _safe_int(getattr(m, 'AvgFanRpm', None))
  if fan_rpm is not None and 0 <= fan_rpm < 20000:
    out['fan_rpm'] = fan_rpm
  fan_pwm = _safe_int(getattr(m, 'AvgFanPwm', None))
  if fan_pwm is not None and 0 <= fan_pwm <= 255:
    out['fan_pwm_pct'] = round(fan_pwm * 100.0 / 255.0)

  # Throttling
  throt = getattr(m, 'ThrottlingPercentage', None)
  if throt is not None:
    try:
      out['throttling_pct'] = max(int(x) for x in throt)
    except Exception:
      pass

  return out


class EgpuTelemetryReporter:
  """Low-overhead periodic telemetry writer for precompiled_worker."""

  def __init__(self, dev: Any = None, gpu_arch: str = '', path: Path = TELEMETRY_PATH):
    self.path = path
    self.gpu_arch = gpu_arch
    iface = getattr(dev, 'iface', None)
    dev_impl = getattr(iface, 'dev_impl', None)
    self.smu = getattr(dev_impl, 'smu', None)
    self._smu_enabled = self.smu is not None
    self._smu_errors = 0
    self._slow_reads = 0
    self._poll_interval = POLL_INTERVAL_S
    self._last_poll = -1e9
    self._exec_ms_ema: float | None = None
    self._last_smu_data: dict[str, Any] = {}

  def maybe_record(self, work_ms: float) -> None:
    if work_ms <= 500.0:
      if self._exec_ms_ema is None:
        self._exec_ms_ema = float(work_ms)
      else:
        self._exec_ms_ema = self._exec_ms_ema * 0.85 + float(work_ms) * 0.15

    now = time.monotonic()
    if now - self._last_poll < self._poll_interval:
      return
    self._last_poll = now

    read_ms = None
    if self._smu_enabled:
      t0 = time.monotonic()
      try:
        smu_data = _read_amd_smu_metrics(self.smu)
        read_ms = round((time.monotonic() - t0) * 1000.0, 2)
        if smu_data is not None:
          self._last_smu_data = smu_data
          self._smu_errors = 0
        else:
          self._smu_enabled = False
        if read_ms > SLOW_READ_THRESHOLD_MS:
          self._slow_reads += 1
          if self._slow_reads >= 3:
            self._poll_interval = SLOW_POLL_INTERVAL_S
        else:
          self._slow_reads = 0
      except Exception:
        self._smu_errors += 1
        if self._smu_errors >= MAX_CONSECUTIVE_SMU_ERRORS:
          self._smu_enabled = False

    payload: dict[str, Any] = {
      'schema_version': SCHEMA_VERSION,
      'updated': time.time(),
      'updated_mono': time.monotonic(),
      'gpu_arch': self.gpu_arch,
      'smu_ok': self._smu_enabled and bool(self._last_smu_data),
      **self._last_smu_data,
    }
    if self._exec_ms_ema is not None:
      payload['exec_ms'] = round(self._exec_ms_ema, 1)
    if read_ms is not None:
      payload['read_ms'] = read_ms

    try:
      tmp = self.path.with_suffix(f'.tmp.{os.getpid()}')
      tmp.write_text(json.dumps(payload, separators=(',', ':')), encoding='utf-8')
      os.replace(tmp, self.path)
    except OSError:
      pass


def read_egpu_telemetry(path: Path = TELEMETRY_PATH, *, use_cache: bool = True) -> dict[str, Any] | None:
  """Read the latest eGPU telemetry snapshot, or None if missing/stale."""
  now = time.monotonic()
  if use_cache and path == TELEMETRY_PATH and now - _ui_cache['at'] < UI_CACHE_TTL_S:
    return _ui_cache['data']

  result: dict[str, Any] | None = None
  try:
    raw = json.loads(path.read_text(encoding='utf-8'))
    if isinstance(raw, dict) and raw.get('schema_version') == SCHEMA_VERSION:
      mono_ts = raw.get('updated_mono')
      if isinstance(mono_ts, (int, float)) and mono_ts <= now + 1.0:
        age = max(0.0, now - float(mono_ts))
      else:
        age = max(0.0, time.time() - float(raw.get('updated') or 0.0))
      if age <= STALE_SECONDS:
        result = {**raw, 'age': round(age, 1)}
  except (OSError, ValueError, TypeError):
    result = None

  if use_cache and path == TELEMETRY_PATH:
    _ui_cache['at'] = now
    _ui_cache['data'] = result
  return result


def format_hud_telemetry(data: dict[str, Any] | None) -> tuple[str, str, str] | None:
  """Return (top_line, sub_line, thermal_level) for the onroad eGPU badge.

  thermal_level is 'normal', 'warm' (>=75C edge or >=88C hotspot), or 'hot' (>=85C edge or >=98C hotspot).
  """
  if not data:
    return None
  temp = data.get('temp_edge_c')
  hotspot = data.get('temp_hotspot_c')
  busy = data.get('gpu_busy_pct')
  if busy is None:
    busy = data.get('gpu_busy_ma_pct')
  power = data.get('power_w')
  exec_ms = data.get('exec_ms')

  level = 'normal'
  if (temp is not None and temp >= 85) or (hotspot is not None and hotspot >= 98):
    level = 'hot'
  elif (temp is not None and temp >= 75) or (hotspot is not None and hotspot >= 88):
    level = 'warm'

  top_parts = ['eGPU']
  if temp is not None:
    top_parts.append(f'{int(round(temp))}°C')
  elif exec_ms is not None:
    top_parts.append(f'{int(round(exec_ms))}ms')
  top_line = ' '.join(top_parts)

  sub_parts: list[str] = []
  if busy is not None:
    sub_parts.append(f'{int(round(busy))}%')
  if power is not None:
    sub_parts.append(f'{int(round(power))}W')
  if exec_ms is not None and temp is not None:
    sub_parts.append(f'{int(round(exec_ms))}ms')
  sub_line = ' '.join(sub_parts)
  return top_line, sub_line, level


def format_settings_telemetry(data: dict[str, Any] | None) -> str:
  """Human-readable summary for Settings -> eGPU."""
  if not data:
    return 'unavailable'
  parts: list[str] = []
  if data.get('temp_edge_c') is not None:
    t = f"{data['temp_edge_c']}°C"
    extras = []
    if data.get('temp_hotspot_c') is not None:
      extras.append(f"Hot {data['temp_hotspot_c']}°C")
    if data.get('temp_mem_c') is not None:
      extras.append(f"Mem {data['temp_mem_c']}°C")
    if extras:
      t += f" ({', '.join(extras)})"
    parts.append(t)
  busy = data.get('gpu_busy_pct', data.get('gpu_busy_ma_pct'))
  if busy is not None:
    parts.append(f"{busy}%")
  if data.get('power_w') is not None:
    parts.append(f"{data['power_w']}W")
  if data.get('gfx_clk_mhz') is not None:
    parts.append(f"{data['gfx_clk_mhz']}MHz")
  if data.get('fan_rpm') is not None:
    parts.append(f"{data['fan_rpm']}RPM")
  if data.get('exec_ms') is not None:
    parts.append(f"{data['exec_ms']}ms")
  return ' · '.join(parts) if parts else 'unavailable'
