"""Regression tests for BrakingAssist: zero positive-accel runaway, zero flat-road
brake-lag pulsation, smooth Vision<->Radar static-lead hold, and downhill assist.
"""
import math
from types import SimpleNamespace

from openpilot.selfdrive.carrot.braking_assist import (
  BrakingAssist,
  SLOW_LEAD_COMFORT_FACTOR,
)


def _cs(v_ego=10.0, a_ego=0.0, gas=False, brake=False):
  return SimpleNamespace(vEgo=v_ego, aEgo=a_ego, gasPressed=gas, brakePressed=brake)


def _rs(status=True, v_lead=0.0, d_rel=40.0):
  return SimpleNamespace(leadOne=SimpleNamespace(status=status, vLead=v_lead, dRel=d_rel))


def _new_ba(enable=True, grade=True, max_grade=0.80):
  ba = BrakingAssist()
  ba._load_params = lambda: None
  ba.enable = enable
  ba.enable_grade = grade
  ba.max_grade = max_grade
  return ba


def test_never_boosts_positive_acceleration_during_turbo_lag():
  ba = _new_ba()
  for _ in range(300):
    out = ba.apply(0.90, _cs(v_ego=8.0, a_ego=0.0), True, -3.5, 2.0)
    assert out <= 0.90 + 1e-6
    assert ba.grade >= 0.0


def test_flat_road_braking_with_actuator_lag_does_not_pulse_or_overshoot():
  ba = _new_ba()
  buf = [0.0] * 40
  a_ego = 0.0
  for step in range(250):
    req = max(-1.5, -0.015 * step)
    out = ba.apply(req, _cs(v_ego=11.0, a_ego=a_ego), True, -3.5, 2.0)
    buf.append(out)
    delayed = buf.pop(0)
    a_ego += (delayed - a_ego) * (0.01 / 0.25)
    assert out >= req - 0.05, f"Unexpected flat-road brake overshoot at step {step}: {out} vs {req}"


def test_downhill_steady_braking_still_applies_smooth_compensation():
  ba = _new_ba()
  buf = [-1.0] * 41
  a_ego = -0.40
  for _ in range(500):
    out = ba.apply(-1.0, _cs(v_ego=16.0, a_ego=a_ego), True, -3.5, 2.0)
    buf.append(out)
    a_ego = buf.pop(0) + 0.60  # 6% downhill
  assert out < -1.25
  assert ba.grade > 0.25


def test_static_lead_comfort_brake_holds_through_vision_radar_jitter():
  ba = _new_ba()
  # Radar detects stopped car -> comfort_brake_factor drops quickly toward 0.65
  for _ in range(10):
    cbf = ba.comfort_brake_factor(_rs(True, v_lead=0.0, d_rel=85.0), dt=0.05)
  assert cbf < SLOW_LEAD_COMFORT_FACTOR + 0.05
  # Brief 0.25s Vision glitch reporting 10 m/s should NOT immediately drop confidence
  for _ in range(5):
    cbf_glitch = ba.comfort_brake_factor(_rs(True, v_lead=10.0, d_rel=82.0), dt=0.05)
  assert cbf_glitch < 0.76
