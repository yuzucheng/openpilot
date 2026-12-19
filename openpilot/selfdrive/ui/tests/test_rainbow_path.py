"""Unit tests for C3 Dynamic Multi-State Rainbow Road (rainbow_path.py)."""

from __future__ import annotations

import json
import pathlib
from types import SimpleNamespace
import unittest

from openpilot.selfdrive.ui.onroad.rainbow_path import (
  DYNAMIC_RAINBOW_PATH_MODE,
  RainbowPathDynamics,
  RainbowTelemetry,
  extract_rainbow_telemetry,
)


class FakeCapnpList:
  """Mimics capnp._DynamicListReader (supports len() & int index, rejects slices)."""
  def __init__(self, items):
    self._items = list(items)

  def __len__(self):
    return len(self._items)

  def __getitem__(self, idx):
    if not isinstance(idx, int):
      raise TypeError("an integer is required")
    return self._items[idx]


class FakeSubMaster:
  """Mimics cereal.messaging.SubMaster (implements __getitem__ & .valid, NOT __contains__)."""
  def __init__(self, **messages):
    self.data = dict(messages)
    self.valid = dict.fromkeys(messages, True)

  def __getitem__(self, s):
    return self.data[s]


def _sample_perspective_chains(n: int = 32):
  """Build a realistic C3 2160x1080 road ribbon (left_chain, right_chain) from hood to horizon."""
  left = []
  right = []
  for i in range(n):
    t = i / max(1, n - 1)
    cx = 1080.0 + 180.0 * (t ** 2)
    y = 1020.0 - 440.0 * (t ** 0.72)
    hw = 420.0 * (1.0 - 0.86 * (t ** 0.72))
    left.append((cx - hw, y))
    right.append((cx + hw, y))
  return left, right


def _settle(dyn: RainbowPathDynamics, tel: RainbowTelemetry, steps: int = 35, dt: float = 0.05) -> str:
  mode = ""
  for _ in range(steps):
    mode = dyn.update(tel, dt)
  return mode


class TestRainbowPath(unittest.TestCase):
  def test_all_morphologies_classified_and_distinct(self):
    cases = [
      ("cruise", RainbowTelemetry(v_ego=22.0, a_ego=0.0, plan_accel=0.0, enabled=True, lat_active=True, long_active=True)),
      ("accel", RainbowTelemetry(v_ego=22.0, a_ego=1.2, plan_accel=1.1, enabled=True, lat_active=True, long_active=True)),
      ("decel", RainbowTelemetry(v_ego=20.0, a_ego=-0.65, plan_accel=-0.6, enabled=True, lat_active=True, long_active=True)),
      ("decel", RainbowTelemetry(v_ego=16.0, a_ego=-1.10, plan_accel=-1.1, enabled=True, lat_active=True, long_active=True, brake_lights=True)),
      ("hard_brake", RainbowTelemetry(v_ego=15.0, a_ego=-2.4, plan_accel=-2.4, enabled=True, lat_active=True, long_active=True, brake_lights=True)),
      ("hold", RainbowTelemetry(v_ego=0.0, a_ego=0.0, enabled=True, lat_active=True, long_active=True, brake_hold=True, brake_lights=True)),
      ("lat_only", RainbowTelemetry(v_ego=18.0, a_ego=0.0, enabled=False, lat_active=True, long_active=False)),
      ("manual", RainbowTelemetry(v_ego=18.0, a_ego=0.0, enabled=False, lat_active=False, long_active=False)),
    ]
    for expected_mode, tel in cases:
      dyn = RainbowPathDynamics()
      got = _settle(dyn, tel)
      self.assertEqual(got, expected_mode, f"Expected {expected_mode}, got {got}")

  def test_speed_proportional_flow_and_zero_when_stopped(self):
    dyn_stop = RainbowPathDynamics()
    _settle(dyn_stop, RainbowTelemetry(v_ego=0.0, enabled=True, lat_active=True, long_active=True))
    self.assertEqual(dyn_stop.flow_dir, 0.0)
    p0 = dyn_stop.chev_phase
    dyn_stop.update(RainbowTelemetry(v_ego=0.0, enabled=True, lat_active=True, long_active=True), 0.1)
    self.assertEqual(dyn_stop.chev_phase, p0)

    dyn_slow = RainbowPathDynamics()
    _settle(dyn_slow, RainbowTelemetry(v_ego=8.0, enabled=True, lat_active=True, long_active=True))
    dyn_fast = RainbowPathDynamics()
    _settle(dyn_fast, RainbowTelemetry(v_ego=30.0, enabled=True, lat_active=True, long_active=True))
    self.assertGreater(dyn_slow.flow_dir, 0.0)
    self.assertGreater(dyn_fast.flow_dir, dyn_slow.flow_dir * 2.5)

  def test_chevrons_always_point_forward_and_only_change_color_by_state(self):
    left, right = _sample_perspective_chains()

    state_tels = [
      ("cruise", RainbowTelemetry(v_ego=22.0, a_ego=0.0, enabled=True, lat_active=True, long_active=True)),
      ("accel", RainbowTelemetry(v_ego=22.0, a_ego=1.3, plan_accel=1.2, enabled=True, lat_active=True, long_active=True)),
      ("decel", RainbowTelemetry(v_ego=18.0, a_ego=-0.65, plan_accel=-0.65, enabled=True, lat_active=True, long_active=True)),
      ("hard_brake", RainbowTelemetry(v_ego=18.0, a_ego=-2.5, plan_accel=-2.5, enabled=True, lat_active=True, long_active=True, brake_lights=True)),
      ("cruise_off", RainbowTelemetry(v_ego=18.0, a_ego=0.0, enabled=False, lat_active=False, long_active=False)),
    ]
    arrow_colors = {}
    for name, tel in state_tels:
      dyn = RainbowPathDynamics()
      _settle(dyn, tel)
      self.assertGreaterEqual(dyn.flow_dir, 0.0, f"{name} must never reverse flow")
      chevs = dyn.build_chevrons(left, right)
      self.assertGreater(len(chevs), 2)
      for ch in chevs:
        self.assertLess(float(ch.outline[1][1]), float(ch.outline[0][1]), f"{name} chevron must stay forward ∧")
      arrow_colors[name] = dyn.arrow_rgb()

    # Cruise = fresh green (G dominates over R and B)
    self.assertGreater(arrow_colors["cruise"][1], 230)
    self.assertGreater(arrow_colors["cruise"][1], arrow_colors["cruise"][0] + 80)
    # Accel = deeper/purer green than cruise (lower R and B as green intensifies!)
    self.assertGreater(arrow_colors["accel"][1], 210)
    self.assertLess(arrow_colors["accel"][0], arrow_colors["cruise"][0] - 50)
    self.assertLess(arrow_colors["accel"][2], arrow_colors["cruise"][2] - 40)
    # Decel = warm orange (R > G > B)
    self.assertGreater(arrow_colors["decel"][0], 230)
    self.assertGreater(arrow_colors["decel"][1], 130)
    self.assertLess(arrow_colors["decel"][2], 70)
    # Hard Brake = deeper red than decel (lower G than decel!)
    self.assertGreater(arrow_colors["hard_brake"][0], 235)
    self.assertLess(arrow_colors["hard_brake"][1], arrow_colors["decel"][1] - 80)
    # Cruise OFF = blue
    self.assertGreater(arrow_colors["cruise_off"][2], 230)
    self.assertLess(arrow_colors["cruise_off"][0], 90)

  def test_rainbow_ribbon_stays_pure_rainbow_and_rails_match_arrow_color(self):
    # All states keep the exact same pure rainbow ribbon hue/saturation (no red/orange wash over the ribbon)
    dyn_c = RainbowPathDynamics()
    dyn_b = RainbowPathDynamics()
    _settle(dyn_c, RainbowTelemetry(v_ego=20.0, enabled=True, lat_active=True, long_active=True))
    _settle(dyn_b, RainbowTelemetry(v_ego=15.0, a_ego=-1.6, enabled=True, lat_active=True, long_active=True, brake_lights=True))
    dyn_b.hue_phase = dyn_c.hue_phase
    self.assertEqual(dyn_c.eval_rgb(0.35), dyn_b.eval_rgb(0.35))
    # Edge rails match interior arrow color exactly
    self.assertEqual(dyn_c.rail_visual().rgb, dyn_c.arrow_rgb())
    self.assertEqual(dyn_b.rail_visual().rgb, dyn_b.arrow_rgb())

    # Lane change left still boosts left_boost > right_boost
    dyn_lc = RainbowPathDynamics()
    _settle(dyn_lc, RainbowTelemetry(
      v_ego=20.0, enabled=True, lat_active=True, long_active=True,
      lane_change_active=True, lane_change_dir="left",
    ))
    rlc = dyn_lc.rail_visual()
    self.assertGreater(rlc.left_boost, 0.1)
    self.assertLess(rlc.right_boost, 0.05)

  def test_stop_bar_only_on_hold_signal_stop_or_close_lead_brake(self):
    left, right = _sample_perspective_chains()

    dyn_open = RainbowPathDynamics()
    _settle(dyn_open, RainbowTelemetry(v_ego=22.0, enabled=True, lat_active=True, long_active=True))
    self.assertIsNone(dyn_open.build_stop_bar(left, right))

    dyn_hold = RainbowPathDynamics()
    _settle(dyn_hold, RainbowTelemetry(v_ego=0.0, enabled=True, lat_active=True, long_active=True, brake_hold=True))
    sb = dyn_hold.build_stop_bar(left, right)
    self.assertIsNotNone(sb)
    self.assertEqual(len(sb.core_quad), 4)

    dyn_lead_brk = RainbowPathDynamics()
    _settle(dyn_lead_brk, RainbowTelemetry(
      v_ego=10.0, a_ego=-2.2, enabled=True, lat_active=True, long_active=True,
      brake_lights=True, has_lead=True, lead_d_rel=14.0,
    ))
    self.assertIsNotNone(dyn_lead_brk.build_stop_bar(left, right))

  def test_width_scale_consistent_and_gradient_stops_valid(self):
    dyn_m = RainbowPathDynamics(); _settle(dyn_m, RainbowTelemetry(enabled=False))
    dyn_c = RainbowPathDynamics(); _settle(dyn_c, RainbowTelemetry(enabled=True, lat_active=True, long_active=True))
    self.assertAlmostEqual(dyn_m.width_scale(), 1.0, places=2)
    self.assertAlmostEqual(dyn_c.width_scale(), 1.0, places=2)

    colors, stops = dyn_c.build_ribbon_gradient_stops()
    self.assertEqual(len(colors), len(stops))
    self.assertLessEqual(len(colors), 20)
    self.assertEqual(stops[0], 0.0)
    self.assertEqual(stops[-1], 1.0)
    self.assertEqual(colors[-1][3], 0)

  def test_extract_rainbow_telemetry_from_submaster(self):
    sm = FakeSubMaster(
      carState=SimpleNamespace(vEgo=20.0, aEgo=-1.2, brakeLights=True, brakePressed=False, gasPressed=False,
                               brakeHoldActive=False, softHoldActive=0, leftBlinker=True, rightBlinker=False),
      selfdriveState=SimpleNamespace(enabled=True),
      longitudinalPlan=SimpleNamespace(accels=FakeCapnpList([-1.1, -1.2, -1.6, -1.8]), allowThrottle=False, xState=SimpleNamespace(raw=3)),
      carControl=SimpleNamespace(latActive=True, longActive=True),
      radarState=SimpleNamespace(leadOne=SimpleNamespace(status=True, dRel=18.5)),
      modelV2=SimpleNamespace(meta=SimpleNamespace(laneChangeState="laneChangeStarting", laneChangeDirection="left")),
      controlsState=SimpleNamespace(activeLaneLine=False),
    )
    tel = extract_rainbow_telemetry(sm)
    self.assertAlmostEqual(tel.v_ego, 20.0)
    self.assertAlmostEqual(tel.plan_accel, -1.1)
    self.assertAlmostEqual(tel.far_plan_accel, -1.8)
    self.assertTrue(tel.brake_lights)
    self.assertTrue(tel.has_lead)
    self.assertAlmostEqual(tel.lead_d_rel, 18.5)
    self.assertTrue(tel.lane_change_active)
    self.assertEqual(tel.lane_change_dir, "left")

  def test_carrot_settings_exposes_dynamic_rainbow_mode_16(self):
    settings_path = pathlib.Path(__file__).resolve().parents[2] / "carrot_settings.json"
    data = json.loads(settings_path.read_text(encoding="utf-8"))
    by_name = {p["name"]: p for p in data["params"]}
    for key in ("ShowPathMode", "ShowPathModeLane"):
      self.assertEqual(by_name[key]["max"], DYNAMIC_RAINBOW_PATH_MODE)
      self.assertEqual(by_name[key]["default"], DYNAMIC_RAINBOW_PATH_MODE)
      self.assertIn("16:", by_name[key]["cdescr"])


if __name__ == "__main__":
  unittest.main()
