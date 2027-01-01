from types import SimpleNamespace as NS

from openpilot.selfdrive.controls.lib.laneless_curve_guard import LanelessCurveGuard


def _make_model(y_left, y_right, p_left=0.9, p_right=0.9, lc_state="off", desire="none", dy10=0.0, curv=0.0):
  xs = [0.0, 2.0, 5.0, 8.0, 10.0, 15.0]
  dummy = NS(x=xs, y=[0.0] * len(xs))
  ll = NS(x=xs, y=[y_left + dy10 * (x / 10.0) + 0.5 * curv * x * x for x in xs])
  rl = NS(x=xs, y=[y_right + dy10 * (x / 10.0) + 0.5 * curv * x * x for x in xs])
  return NS(
    laneLines=[dummy, ll, rl, dummy],
    laneLineProbs=[0.0, p_left, p_right, 0.0],
    meta=NS(laneChangeState=lc_state, desire=desire),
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
  # Right curve (+curv = 1/90m), car shifted 0.55m right (toward inner right line): y_left=-2.35, y_right=+1.25
  m = _make_model(-2.35, 1.25, curv=1.0 / 90.0)
  cs = _make_cs(55.0)
  out = 1.0 / 90.0
  for _ in range(20):
    out, mode = g.apply(m, cs, 1.0 / 90.0, poll_vision=False)
  assert mode == "center"
  assert 0.0 < out < 1.0 / 90.0  # pulls away from inner apex even on tight R=90m curves


def test_straight_road_anti_right_bias_and_path_offset():
  g = LanelessCurveGuard(dt=0.05)
  # Straight road (curv=0), car drifted +0.30m right: y_left=-2.10, y_right=+1.50
  m = _make_model(-2.10, 1.50, p_left=0.85, p_right=0.85, curv=0.0)
  cs = _make_cs(100.0)
  for _ in range(60):
    out_zero, mode = g.apply(m, cs, 0.0008, poll_vision=False, path_offset_m=0.0)
  assert mode == "straight_center"
  assert out_zero < 0.0002  # actively counteracts rightward model drift

  g2 = LanelessCurveGuard(dt=0.05)
  m_center = _make_model(-1.80, 1.80, p_left=0.85, p_right=0.85, curv=0.0)
  for _ in range(30):
    out_center, mode2 = g2.apply(m_center, cs, 0.0, poll_vision=False, path_offset_m=0.0)
  g3 = LanelessCurveGuard(dt=0.05)
  for _ in range(30):
    out_left, mode3 = g3.apply(m_center, cs, 0.0, poll_vision=False, path_offset_m=-0.10)
  assert mode2 == "straight_center" and mode3 == "straight_center"
  assert out_left < out_center - 1e-4  # negative PathOffset pulls further left


def test_straight_road_low_confidence_no_intervention():
  g = LanelessCurveGuard(dt=0.05)
  # p=0.60 is below STRAIGHT_MIN_LANE_PROB (0.65) -> must not intervene on straight road
  m = _make_model(-2.10, 1.50, p_left=0.60, p_right=0.60, curv=0.0)
  cs = _make_cs(80.0)
  out, mode = g.apply(m, cs, 0.0, poll_vision=False)
  assert mode == "straight"
  assert abs(out) < 1e-6


def test_turn_desire_immediate_cutout():
  g = LanelessCurveGuard(dt=0.05)
  m = _make_model(-2.10, 1.50, p_left=0.9, p_right=0.9, desire="turnRight", curv=0.01)
  cs = _make_cs(35.0)
  out, mode = g.apply(m, cs, 0.01, poll_vision=False)
  assert mode == "cutout"
  assert out == 0.01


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
  assert mode == "straight_center"
  assert abs(out) < 1e-6


def test_cone_workzone_immediate_cutout():
  g = LanelessCurveGuard(dt=0.05)
  g._cone_ahead = True
  m = _make_model(-2.35, 1.25, curv=0.0025)
  cs = _make_cs(100.0)
  out, mode = g.apply(m, cs, 0.0025, poll_vision=False)
  assert mode == "cutout"
  assert out == 0.0025


def test_wide_highway_exit_immediate_cutout():
  g = LanelessCurveGuard(dt=0.05)
  # Right exit widens lane to 5.6m
  m = _make_model(-1.8, 3.8, curv=0.0025)
  cs = _make_cs(100.0)
  out, mode = g.apply(m, cs, 0.0025, poll_vision=False)
  assert mode == "unclear_or_wide"
  assert out == 0.0025


def test_evasive_obstacle_avoidance_yields_even_if_cone_missed():
  g = LanelessCurveGuard(dt=0.05)
  # Vision missed cone (_cone_ahead=False), but E2E model plans -0.90m left evasion at x=12m
  xs = [0.0, 2.0, 5.0, 8.0, 10.0, 12.0, 15.0]
  dummy = NS(x=xs, y=[0.0] * len(xs))
  ll = NS(x=xs, y=[-1.8] * len(xs))
  rl = NS(x=xs, y=[+1.8] * len(xs))
  pos = NS(x=xs, y=[-0.90 * min(1.0, x / 12.0) for x in xs])
  m = NS(
    laneLines=[dummy, ll, rl, dummy],
    laneLineProbs=[0.0, 0.9, 0.9, 0.0],
    position=pos,
    meta=NS(laneChangeState="off", desire="none"),
  )
  cs = _make_cs(70.0)
  out, mode = g.apply(m, cs, -0.004, poll_vision=False)
  assert mode == "evasive_cutout"
  assert out == -0.004


def test_lane_drop_smooth_fadeout_no_step_jump():
  g = LanelessCurveGuard(dt=0.01)
  m_good = _make_model(-2.15, 1.45, p_left=0.9, p_right=0.9, curv=0.0)
  cs = _make_cs(100.0)
  for _ in range(150):
    prev_out, mode = g.apply(m_good, cs, 0.0, poll_vision=False)
  assert mode == "straight_center"
  assert prev_out < -0.0004

  # Sudden 1-frame lane-line confidence drop must NOT snap back to 0 in one tick
  m_drop = _make_model(-2.15, 1.45, p_left=0.3, p_right=0.3, curv=0.0)
  drop_out, drop_mode = g.apply(m_drop, cs, 0.0, poll_vision=False)
  assert drop_mode == "unclear_or_wide"
  assert abs(drop_out - prev_out) < 1e-4  # jerk-limited smooth fadeout


def test_high_lane_std_attenuates_correction():
  g = LanelessCurveGuard(dt=0.05)
  m = _make_model(-2.15, 1.45, p_left=0.9, p_right=0.9, curv=0.0)
  m.laneLineStds = [0.1, 0.35, 0.35, 0.1]  # noisy/blurry lines -> std_w == 0
  cs = _make_cs(90.0)
  for _ in range(20):
    out, _ = g.apply(m, cs, 0.0, poll_vision=False)
  assert abs(out) < 1e-6


def test_high_speed_slew_rate_limits_lateral_jerk():
  g = LanelessCurveGuard(dt=0.01)
  m = _make_model(-2.30, 1.30, p_left=0.95, p_right=0.95, curv=0.0)
  cs = _make_cs(100.0)
  prev = 0.0
  v = 100.0 / 3.6
  for _ in range(50):
    out, _ = g.apply(m, cs, 0.0, poll_vision=False)
    jerk = abs(out - prev) * v * v / 0.01
    assert jerk <= 0.76  # strictly bounded by CORR_MAX_JERK_MS3 (0.75 m/s^3)
    prev = out
