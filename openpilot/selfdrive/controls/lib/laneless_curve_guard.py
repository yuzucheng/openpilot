"""Unified Laneless curve-centering & heavy-vehicle avoidance guard.

Runs directly on the end-to-end (laneless) curvature output in controlsd so that:
1. Priority 1 (highest): Cones/workzones, blinkers, lane changes, manual steering,
   low lane-line confidence, or abnormal lane widths (exits/merges) -> 0 intervention.
2. Priority 2: Adjacent heavy vehicles (from /dev/shm/c3_vision_state.json, with
   blindspot safety checks) -> smoothly shift target away from the heavy vehicle
   by up to 0.42 m while preserving >= 0.35 m tire margin on the far lane line.
3. Priority 3: All-speed clear-lane curves (25 ~ 130 km/h) -> gentle PD centering
   to eliminate apex cutting without ever reverting to rigid lanefull mode.
"""

import json
import math
import time

MIN_SPEED_MS = 7.0             # >= 25.2 km/h (below this, low_speed_turn_guard handles 90-deg turns)
MIN_CURVE_CURV = 0.0005        # R < 2000 m
MIN_LANE_PROB = 0.55
STRAIGHT_MIN_LANE_PROB = 0.65  # stricter confidence required on straight roads
MIN_LANE_WIDTH = 2.7
MAX_LANE_WIDTH = 4.6
CAR_HALF_WIDTH = 0.95          # ~1.90 m SUV width
FAR_LINE_TIRE_MARGIN = 0.35
MAX_HEAVY_SHIFT = 0.42
MAX_PATH_OFFSET_M = 0.35
EVASIVE_MODEL_DEV_M = 0.60     # yield immediately if E2E model deliberately steers >0.60m off centerline ahead (obstacle avoidance)

STRAIGHT_DEADBAND_M = 0.05
STRAIGHT_KP = 0.0038
STRAIGHT_KI = 0.0028
STRAIGHT_KD = 0.065
STRAIGHT_MAX_CORR = 0.0024
STRAIGHT_SMOOTH_TAU = 0.25

CENTER_DEADBAND_M = 0.06
CENTER_KP = 0.0044
CENTER_KI = 0.0025
CENTER_KD = 0.065
CENTER_MAX_CORR = 0.0028
CENTER_MAX_REDUCE_FRAC = 0.50

NUDGE_DEADBAND_M = 0.05
NUDGE_KP = 0.0045
NUDGE_KI = 0.0025
NUDGE_KD = 0.070
NUDGE_MAX_CORR = 0.0030

INTEGRAL_MAX_CORR = 0.0022

VISION_STATE_PATH = "/dev/shm/c3_vision_state.json"
VISION_FRESH_NS = 2_200_000_000


def _fit_quad_origin(xs, ys):
  """Least-squares quadratic y = c0 + c1*x + c2*x^2 over near/mid range (0..18m).

  Returns (c0, c1, 2*c2) = (y0, dy/dx at 0, curvature d2y/dx2).
  Suppresses per-point vision noise while remaining completely immune to curve
  contamination in heading estimation.
  """
  s0 = s1 = s2 = s3 = s4 = 0.0
  sy0 = sy1 = sy2 = 0.0
  for x, y in zip(xs, ys):
    xf = float(x)
    if xf < -0.1 or xf > 18.5:
      continue
    yf = float(y)
    x2 = xf * xf
    s0 += 1.0
    s1 += xf
    s2 += x2
    s3 += x2 * xf
    s4 += x2 * x2
    sy0 += yf
    sy1 += xf * yf
    sy2 += x2 * yf

  if s0 < 3.0:
    return float(ys[0]), 0.0, 0.0

  # Solve symmetric 3x3 normal equations via Cramer's rule
  det = (
    s0 * (s2 * s4 - s3 * s3)
    - s1 * (s1 * s4 - s2 * s3)
    + s2 * (s1 * s3 - s2 * s2)
  )
  if abs(det) < 1e-9:
    return float(ys[0]), 0.0, 0.0

  det0 = (
    sy0 * (s2 * s4 - s3 * s3)
    - s1 * (sy1 * s4 - s3 * sy2)
    + s2 * (sy1 * s3 - s2 * sy2)
  )
  det1 = (
    s0 * (sy1 * s4 - s3 * sy2)
    - sy0 * (s1 * s4 - s2 * s3)
    + s2 * (s1 * sy2 - sy1 * s2)
  )
  det2 = (
    s0 * (s2 * sy2 - sy1 * s3)
    - s1 * (s1 * sy2 - sy1 * s2)
    + sy0 * (s1 * s3 - s2 * s2)
  )
  c0 = det0 / det
  c1 = det1 / det
  c2 = det2 / det
  return c0, c1, 2.0 * c2


def _interp_y(xs, ys, target_x: float) -> float | None:
  if xs is None or ys is None or len(xs) < 2 or len(xs) != len(ys):
    return None
  for i in range(1, len(xs)):
    x0, x1 = float(xs[i - 1]), float(xs[i])
    if x1 >= target_x:
      if abs(x1 - x0) < 1e-6:
        return float(ys[i])
      t = (target_x - x0) / (x1 - x0)
      return float(ys[i - 1]) + t * (float(ys[i]) - float(ys[i - 1]))
  return None


def _sample_lane_geom(lane_lines, lane_probs):
  """Extract (y_left0, y_right0, p_left, p_right, psi_err, lane_curv, yc_12m) from modelV2.laneLines."""
  if lane_lines is None or lane_probs is None or len(lane_lines) < 3 or len(lane_probs) < 3:
    return None
  p_left = float(lane_probs[1])
  p_right = float(lane_probs[2])
  ll = lane_lines[1]
  rl = lane_lines[2]
  if len(ll.y) < 5 or len(rl.y) < 5 or len(ll.x) < 5 or len(rl.x) < 5:
    return None

  yl0, sl_l, curv_l = _fit_quad_origin(ll.x, ll.y)
  yr0, sl_r, curv_r = _fit_quad_origin(rl.x, rl.y)
  slope0 = 0.5 * (sl_l + sl_r)
  lane_curv = 0.5 * (curv_l + curv_r)
  # If lane center moves right (+y) ahead at x=0, car heading is pointed left -> psi_err < 0
  psi_err = -math.atan(slope0)
  yc0 = 0.5 * (yl0 + yr0)
  yc_12m = yc0 + slope0 * 12.0 + 0.5 * lane_curv * 144.0
  return yl0, yr0, p_left, p_right, psi_err, lane_curv, yc_12m


class LanelessCurveGuard:
  def __init__(self, dt: float = 0.01):
    self.dt = dt
    self._poll_cnt = 0
    self._heavy_left = False
    self._heavy_right = False
    self._cone_ahead = False
    self._target_offset_filt = 0.0
    self._corr_filt = 0.0
    self._i_term = 0.0
    self.last_mode = "init"

  def reset(self):
    self._target_offset_filt = 0.0
    self._corr_filt = 0.0
    self._i_term = 0.0
    self.last_mode = "reset"

  def _poll_vision_state(self):
    # At 100 Hz controlsd, poll every 20 ticks = 5 Hz (zero disk I/O, tmpfs /dev/shm)
    self._poll_cnt += 1
    if self._poll_cnt < 20:
      return
    self._poll_cnt = 0
    self._heavy_left = False
    self._heavy_right = False
    self._cone_ahead = False
    try:
      with open(VISION_STATE_PATH, "r", encoding="utf-8") as f:
        vs = json.load(f)
      age = time.monotonic_ns() - int(vs.get("mono_ns", 0))
      if 0 <= age <= VISION_FRESH_NS:
        self._heavy_left = bool(vs.get("heavy_left", False))
        self._heavy_right = bool(vs.get("heavy_right", False))
        self._cone_ahead = bool(vs.get("cone_ahead", False))
    except Exception:
      pass

  def _smooth(self, prev: float, target: float, tau: float) -> float:
    alpha = 1.0 - math.exp(-self.dt / tau) if tau > 0.0 else 1.0
    return prev + alpha * (target - prev)

  def apply(self, model_v2, CS, raw_curv: float, *, poll_vision: bool = True, path_offset_m: float = 0.0) -> tuple[float, str]:
    if poll_vision:
      self._poll_vision_state()

    meta = getattr(model_v2, "meta", None)
    lc_state = str(getattr(meta, "laneChangeState", "off"))
    desire = str(getattr(meta, "desire", "none"))
    blinker = bool(getattr(CS, "leftBlinker", False) or getattr(CS, "rightBlinker", False))
    steer_pressed = bool(getattr(CS, "steeringPressed", False))
    v_ego = float(getattr(CS, "vEgo", 0.0))

    # Priority 1: immediate cutout for safety / workzones / lane changes / active turn desire / low speed
    if (
      self._cone_ahead
      or blinker
      or steer_pressed
      or lc_state != "off"
      or desire not in ("none", "keep", "0", "")
      or v_ego < MIN_SPEED_MS
    ):
      self._target_offset_filt = self._smooth(self._target_offset_filt, 0.0, 0.25)
      self._corr_filt = self._smooth(self._corr_filt, 0.0, 0.15)
      self._i_term = self._smooth(self._i_term, 0.0, 0.30)
      self.last_mode = "cutout"
      return raw_curv, self.last_mode

    geom = _sample_lane_geom(getattr(model_v2, "laneLines", None), getattr(model_v2, "laneLineProbs", None))
    if geom is None:
      self._corr_filt = self._smooth(self._corr_filt, 0.0, 0.20)
      self._i_term = self._smooth(self._i_term, 0.0, 0.40)
      self.last_mode = "no_lanes"
      return raw_curv, self.last_mode

    y_left, y_right, p_left, p_right, psi_err, lane_curv, yc_12m = geom
    lane_w = y_right - y_left
    if not (MIN_LANE_WIDTH <= lane_w <= MAX_LANE_WIDTH) or p_left < MIN_LANE_PROB or p_right < MIN_LANE_PROB:
      self._target_offset_filt = self._smooth(self._target_offset_filt, 0.0, 0.30)
      self._corr_filt = self._smooth(self._corr_filt, 0.0, 0.20)
      self._i_term = self._smooth(self._i_term, 0.0, 0.40)
      self.last_mode = "unclear_or_wide"
      return raw_curv, self.last_mode

    # Evasive-maneuver protection: if E2E model deliberately plans >0.60m off the
    # lane centerline 12m ahead on a straight (or away from curve apex), yield
    # immediately so we never fight obstacle/workzone avoidance even if vision missed cones.
    pos = getattr(model_v2, "position", None)
    if pos is not None:
      y_mod_12m = _interp_y(getattr(pos, "x", None), getattr(pos, "y", None), 12.0)
      if y_mod_12m is not None:
        model_dev = y_mod_12m - yc_12m
        is_evasive_on_straight = abs(lane_curv) < MIN_CURVE_CURV and abs(model_dev) > EVASIVE_MODEL_DEV_M
        is_evasive_away_from_apex = abs(lane_curv) >= MIN_CURVE_CURV and abs(model_dev) > 0.75 and (model_dev * lane_curv < 0.0)
        if is_evasive_on_straight or is_evasive_away_from_apex:
          self._target_offset_filt = self._smooth(self._target_offset_filt, 0.0, 0.20)
          self._corr_filt = self._smooth(self._corr_filt, 0.0, 0.15)
          self._i_term = self._smooth(self._i_term, 0.0, 0.25)
          self.last_mode = "evasive_cutout"
          return raw_curv, self.last_mode

    # Current car offset in lane (+ right of center, - left of center)
    car_offset = -0.5 * (y_left + y_right)

    # Priority 2: Heavy-vehicle lateral avoidance (with blindspot guard on target side)
    left_bs = bool(getattr(CS, "leftBlindspot", False) or getattr(CS, "leftBlindspotOem", False) or getattr(CS, "leftBlindspotOnnx", False))
    right_bs = bool(getattr(CS, "rightBlindspot", False) or getattr(CS, "rightBlindspotOem", False) or getattr(CS, "rightBlindspotOnnx", False))
    max_safe_shift = max(0.0, 0.5 * lane_w - CAR_HALF_WIDTH - FAR_LINE_TIRE_MARGIN)
    base_offset = max(-min(MAX_PATH_OFFSET_M, max_safe_shift), min(min(MAX_PATH_OFFSET_M, max_safe_shift), float(path_offset_m)))

    heavy_target = base_offset
    heavy_active = False
    if self._heavy_left and not self._heavy_right and not right_bs:
      heavy_target = min(MAX_HEAVY_SHIFT, max_safe_shift)
      heavy_active = (heavy_target - base_offset) > 0.05
    elif self._heavy_right and not self._heavy_left and not left_bs:
      heavy_target = -min(MAX_HEAVY_SHIFT, max_safe_shift)
      heavy_active = (base_offset - heavy_target) > 0.05

    self._target_offset_filt = self._smooth(self._target_offset_filt, heavy_target, 0.8)

    if heavy_active or abs(self._target_offset_filt - base_offset) > 0.04:
      mode = "nudge"
      target_offset = self._target_offset_filt
      deadband = NUDGE_DEADBAND_M
      kp, ki, kd, max_corr, smooth_tau = NUDGE_KP, NUDGE_KI, NUDGE_KD, NUDGE_MAX_CORR, 0.20
    elif abs(lane_curv) >= MIN_CURVE_CURV:
      # Priority 3: All-speed clear-lane curve centering (triggered by true road curvature)
      mode = "center"
      target_offset = base_offset
      deadband = CENTER_DEADBAND_M
      kp, ki, kd, max_corr, smooth_tau = CENTER_KP, CENTER_KI, CENTER_KD, CENTER_MAX_CORR, 0.20
    elif p_left >= STRAIGHT_MIN_LANE_PROB and p_right >= STRAIGHT_MIN_LANE_PROB:
      # Priority 4: Gentle straight-road anti-bias centering (eliminates model right-drift
      # while keeping PathOffset effective and immediately yielding on unclear/workzone roads)
      mode = "straight_center"
      target_offset = base_offset
      deadband = STRAIGHT_DEADBAND_M
      kp, ki, kd, max_corr, smooth_tau = STRAIGHT_KP, STRAIGHT_KI, STRAIGHT_KD, STRAIGHT_MAX_CORR, STRAIGHT_SMOOTH_TAU
    else:
      self._corr_filt = self._smooth(self._corr_filt, 0.0, 0.25)
      self._i_term = self._smooth(self._i_term, 0.0, 0.50)
      self.last_mode = "straight"
      return raw_curv + self._corr_filt, self.last_mode

    err = target_offset - car_offset  # > 0 steer right (+curv), < 0 steer left (-curv)
    if abs(err) <= deadband:
      eff_err = 0.0
    else:
      eff_err = math.copysign(abs(err) - deadband, err)
      # Fast unwind if integral opposes current error (e.g. S-curve reversal)
      if eff_err * self._i_term < 0.0:
        self._i_term = self._smooth(self._i_term, 0.0, 0.20)
      self._i_term = max(-INTEGRAL_MAX_CORR, min(INTEGRAL_MAX_CORR, self._i_term + ki * eff_err * self.dt))

    raw_corr = kp * eff_err + self._i_term - kd * psi_err
    raw_corr = max(-max_corr, min(max_corr, raw_corr))

    # In pure curve-centering mode, never invert the turn direction (max 50% reduction)
    if mode == "center" and raw_corr * raw_curv < 0.0:
      raw_corr = math.copysign(min(abs(raw_corr), CENTER_MAX_REDUCE_FRAC * abs(raw_curv)), raw_corr)

    self._corr_filt = self._smooth(self._corr_filt, raw_corr, smooth_tau)
    self.last_mode = mode
    return raw_curv + self._corr_filt, mode
