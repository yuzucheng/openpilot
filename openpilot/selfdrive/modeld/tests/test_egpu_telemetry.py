import json
from types import SimpleNamespace as NS

from openpilot.selfdrive.modeld.egpu_telemetry import (
  EgpuTelemetryReporter,
  format_hud_telemetry,
  format_settings_telemetry,
  read_egpu_telemetry,
)


def _fake_dev(temp_edge=58, temp_hotspot=66, temp_mem=62, busy=48, power=45, clk=1850, fan_rpm=1200):
  smu_mod = NS(
    TABLE_SMU_METRICS=5,
    TEMP_EDGE=0,
    TEMP_HOTSPOT=1,
    TEMP_MEM=4,
    SmuMetricsExternal_t=object,
  )
  metrics = NS(
    AvgTemperature=[temp_edge, temp_hotspot, 0, 0, temp_mem, 0, 0, 0, 0, 0, 0, 0],
    AverageGfxActivity=busy,
    MovingAverageGfxActivity=busy,
    AverageUclkActivity=20,
    AverageSocketPower=power,
    AverageTotalBoardPower=power + 3,
    MovingAverageSocketPower=power,
    AverageGfxclkFrequencyPostDs=clk,
    CurrClock=[clk],
    AvgFanRpm=fan_rpm,
    AvgFanPwm=128,
    ThrottlingPercentage=[0, 0],
  )
  smu = NS(smu_mod=smu_mod, read_table=lambda _t, _arg: NS(SmuMetrics=metrics))
  return NS(iface=NS(dev_impl=NS(smu=smu)))


def test_reporter_writes_and_formats_metrics(tmp_path):
  path = tmp_path / 'egpu.json'
  reporter = EgpuTelemetryReporter(_fake_dev(), gpu_arch='gfx1200', path=path)
  reporter.maybe_record(41.8)
  data = read_egpu_telemetry(path, use_cache=False)
  assert data is not None
  assert data['temp_edge_c'] == 58
  assert data['temp_hotspot_c'] == 66
  assert data['temp_mem_c'] == 62
  assert data['gpu_busy_pct'] == 48
  assert data['power_w'] == 45
  assert data['gfx_clk_mhz'] == 1850
  assert data['fan_rpm'] == 1200
  assert data['exec_ms'] == 41.8

  top, sub, level = format_hud_telemetry(data)
  assert top == 'eGPU 58°C'
  assert sub == '48% 45W 42ms'
  assert level == 'normal'
  assert '58°C' in format_settings_telemetry(data)
  assert 'Hot 66°C' in format_settings_telemetry(data)


def test_thermal_warning_levels_and_circuit_breaker(tmp_path):
  assert format_hud_telemetry({'temp_edge_c': 78, 'gpu_busy_pct': 60, 'power_w': 80, 'exec_ms': 42})[2] == 'warm'
  assert format_hud_telemetry({'temp_edge_c': 86, 'gpu_busy_pct': 90, 'power_w': 115, 'exec_ms': 45})[2] == 'hot'
  assert format_hud_telemetry({'temp_edge_c': 68, 'temp_hotspot_c': 99})[2] == 'hot'

  def _boom(_t, _arg):
    raise RuntimeError('smu timeout')

  bad_dev = NS(iface=NS(dev_impl=NS(smu=NS(smu_mod=NS(TABLE_SMU_METRICS=5, SmuMetricsExternal_t=object), read_table=_boom))))
  path = tmp_path / 'egpu_err.json'
  reporter = EgpuTelemetryReporter(bad_dev, gpu_arch='gfx1200', path=path)
  for _ in range(4):
    reporter._last_poll = -1e9
    reporter.maybe_record(40.0)
  assert not reporter._smu_enabled
  raw = json.loads(path.read_text())
  assert raw['exec_ms'] == 40.0
  assert raw['smu_ok'] is False
