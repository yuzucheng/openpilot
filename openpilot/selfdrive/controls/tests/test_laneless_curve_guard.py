from types import SimpleNamespace as NS

from openpilot.selfdrive.controls.lib.laneless_curve_guard import LanelessCurveGuard


def _make_model(y_left, y_right, p_left=0.9, p_right=0.9, lc_state="off", dy10=0.0):
  xs = [0.0, 2.0, 5.0, 8.0, 10.0, 15.0]
  dummy = NS(x=xs, y=[0.0] * len(xs))
  ll = NS(x=xs, y=[y_left + dy10 * (x / 10.0) for x in xs])
  rl = NS(x=xs, y=[y_right + dy10 * (x / 10.0) for x in xs])
  return NS(
    laneLines=[dummy, ll, rl, dummy],
    laneLineProbs=[0.0, p_left, p_right, 0.0],
    meta=NS(laneChangeState=lc_state),
  )


def _make_cs(v_kph=100.0, left_b=False, right_b=False, steer_p=False, left_bs=False, right_bs=False):
  return NS(
    vEgo=v_kph / 3.6,
    leftBlinker=left_b,
    rightBlinker=right_b,
    steeringPressed=steer_p,
    leftBlindspot=left_bs,
    rightBlindspot=right_bs,
  )


def test_curve_centering_pushes_away_from_inner_apex():
  g = LanelessCurveGuard(dt=0.05)
  # Right curve (+curv), car shifted 0.55m right (toward inner right line): y_left=-2.35, y_right=+1.25
  m = _make_model(-2.35, 1.25)
  cs = _make_cs(100.0)
  out = 0.0025
  for _ in range(20):
    out, mode = g.apply(m, cs, 0.0025, poll_vision=False)
  assert mode == "center"
  assert 0.0 < out < 0.0025  # reduced right curvature to pull back to lane center, never flipped


def test_heavy_vehicle_nudge_overrides_curve_centering():
  g = LanelessCurveGuard(dt=0.05)
  g._heavy_right = True
  # Car currently centered in 3.6m lane, heavy truck on right -> should steer left (-curv)
  m = _make_model(-1.8, 1.8)
  cs = _make_cs(100.0)
  for _ in range(40):
    out, mode = g.apply(m, cs, 0.0, poll_vision=False)
  assert mode == "nudge"
  assert out < -0.0005


def test_heavy_vehicle_nudge_blocked_by_target_side_blindspot():
  g = LanelessCurveGuard(dt=0.05)
  g._heavy_right = True
  m = _make_model(-1.8, 1.8)
  cs = _make_cs(100.0, left_bs=True)  # blindspot on left -> must not nudge left
  out, mode = g.apply(m, cs, 0.0, poll_vision=False)
  assert mode == "straight"
  assert abs(out) < 1e-6


def test_cone_workzone_immediate_cutout():
  g = LanelessCurveGuard(dt=0.05)
  g._cone_ahead = True
  m = _make_model(-2.35, 1.25)
  cs = _make_cs(100.0)
  out, mode = g.apply(m, cs, 0.0025, poll_vision=False)
  assert mode == "cutout"
  assert out == 0.0025


def test_wide_highway_exit_immediate_cutout():
  g = LanelessCurveGuard(dt=0.05)
  # Right exit widens lane to 5.6m
  m = _make_model(-1.8, 3.8)
  cs = _make_cs(100.0)
  out, mode = g.apply(m, cs, 0.0025, poll_vision=False)
  assert mode == "unclear_or_wide"
  assert out == 0.0025
