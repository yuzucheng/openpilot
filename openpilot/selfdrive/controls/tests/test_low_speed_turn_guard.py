import numpy as np

from openpilot.selfdrive.controls.lib.low_speed_turn_guard import (
  DEFAULT_LAT_SMOOTH_TAU,
  SHARP_TURN_LAT_SMOOTH_TAU,
  adjust_low_speed_turn_curvature,
)


def _xs():
  return np.linspace(0.0, 20.0, 21)


def test_passthrough_at_higher_speed():
  xs = _xs()
  ys = 0.04 * (xs ** 2)  # sharp right turn geometry
  adj, tau, trig = adjust_low_speed_turn_curvature(xs, ys, v_ego=8.0, raw_curv=-0.005)
  assert adj == -0.005
  assert tau == DEFAULT_LAT_SMOOTH_TAU
  assert trig is False


def test_anti_reverse_on_low_speed_sharp_right_turn():
  # Mirrors 14:51:03.5 real log: path bends strongly right, action head still lags negative.
  xs = np.array([0.0, 1.5, 3.2, 5.2, 7.1, 8.7, 9.9, 11.4, 12.5, 13.5])
  ys = np.array([0.0, 0.03, 0.10, 0.25, 0.58, 1.18, 2.30, 4.04, 6.51, 9.96])
  adj, tau, trig = adjust_low_speed_turn_curvature(xs, ys, v_ego=4.8, raw_curv=-0.0039)
  assert trig is True
  assert tau == SHARP_TURN_LAT_SMOOTH_TAU
  assert adj > 0.015  # reversed sign eliminated and nudged toward right turn


def test_anti_reverse_on_low_speed_sharp_left_turn():
  xs = np.array([0.0, 1.5, 3.2, 5.2, 7.1, 8.7, 9.9, 11.4, 12.5, 13.5])
  ys = -np.array([0.0, 0.03, 0.10, 0.25, 0.58, 1.18, 2.30, 4.04, 6.51, 9.96])
  adj, tau, trig = adjust_low_speed_turn_curvature(xs, ys, v_ego=4.5, raw_curv=0.004)
  assert trig is True
  assert tau == SHARP_TURN_LAT_SMOOTH_TAU
  assert adj < -0.015


def test_s_curve_obstacle_avoidance_does_not_trigger():
  # Near curves right, far curves back left (S-curve avoidance).
  xs = _xs()
  ys = np.interp(xs, [0.0, 5.0, 10.0, 15.0, 20.0], [0.0, 0.4, 1.2, -0.5, -0.2])
  adj, tau, trig = adjust_low_speed_turn_curvature(xs, ys, v_ego=4.5, raw_curv=-0.002)
  assert trig is False
  assert adj == -0.002
  assert tau == DEFAULT_LAT_SMOOTH_TAU


def test_gentle_curve_does_not_trigger():
  xs = _xs()
  ys = 0.003 * (xs ** 2)  # y10 = 0.3 m, gentle road curve
  adj, tau, trig = adjust_low_speed_turn_curvature(xs, ys, v_ego=4.5, raw_curv=0.005)
  assert trig is False
  assert adj == 0.005
  assert tau == DEFAULT_LAT_SMOOTH_TAU


def test_strong_raw_curvature_preserved_with_fast_smooth():
  xs = np.array([0.0, 1.5, 3.2, 5.2, 7.1, 8.7, 9.9, 11.4, 12.5, 13.5])
  ys = np.array([0.0, 0.03, 0.10, 0.25, 0.58, 1.18, 2.30, 4.04, 6.51, 9.96])
  adj, tau, trig = adjust_low_speed_turn_curvature(xs, ys, v_ego=4.5, raw_curv=0.06)
  assert trig is True
  assert adj == 0.06
  assert tau == SHARP_TURN_LAT_SMOOTH_TAU
