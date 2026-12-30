"""Low-speed sharp-turn guard for end-to-end lateral curvature.

Prevents the model's action head (desiredCurvature) from commanding an opposite
direction or lagging severely behind when modelV2.position clearly plans a
monotonic low-speed sharp turn (e.g., 90-degree tight turns at < 23 km/h).
"""

import numpy as np

DEFAULT_LAT_SMOOTH_TAU = 0.1
SHARP_TURN_LAT_SMOOTH_TAU = 0.025
MIN_SPEED_MS = 0.5
MAX_SPEED_MS = 6.5  # ~23.4 km/h
MIN_PATH_END_X = 12.0
MAX_GEOM_CURV = 0.12
MIN_GEOM_BLEND_RATIO = 0.45


def adjust_low_speed_turn_curvature(pos_x, pos_y, v_ego: float, raw_curv: float) -> tuple[float, float, bool]:
  """Return (adjusted_curvature, smooth_tau, triggered).

  Only activates in low-speed (< 23.4 km/h) monotonic sharp turns where near,
  mid, and far path points all curve strongly to the same side (filtering out
  S-curves and obstacle avoidance).
  """
  if not (MIN_SPEED_MS < v_ego < MAX_SPEED_MS):
    return raw_curv, DEFAULT_LAT_SMOOTH_TAU, False

  if pos_x is None or pos_y is None or len(pos_x) < 8 or len(pos_x) != len(pos_y):
    return raw_curv, DEFAULT_LAT_SMOOTH_TAU, False

  x_end = float(pos_x[-1])
  if x_end < MIN_PATH_END_X:
    return raw_curv, DEFAULT_LAT_SMOOTH_TAU, False

  x_far = min(15.0, x_end)
  y5, y10, y_far = (float(v) for v in np.interp([5.0, 10.0, x_far], pos_x, pos_y))

  # Require near, mid, and far points to bend monotonically to the exact same side.
  if y5 * y10 <= 0.0 or y10 * y_far <= 0.0:
    return raw_curv, DEFAULT_LAT_SMOOTH_TAU, False

  ay5, ay10, ay_far = abs(y5), abs(y10), abs(y_far)
  if ay5 < 0.08 or ay10 < 0.85 or ay_far < 2.8:
    return raw_curv, DEFAULT_LAT_SMOOTH_TAU, False
  if ay10 < 1.8 * ay5 or ay_far < 1.6 * ay10:
    return raw_curv, DEFAULT_LAT_SMOOTH_TAU, False

  # Pure-pursuit geometric curvature at x = 10 m, clamped to safe bounds.
  geom_curv = float(np.clip((2.0 * y10) / (100.0 + y10 * y10), -MAX_GEOM_CURV, MAX_GEOM_CURV))
  sign = 1.0 if y10 > 0.0 else -1.0
  min_target = MIN_GEOM_BLEND_RATIO * abs(geom_curv)

  if raw_curv * sign < min_target:
    return sign * min_target, SHARP_TURN_LAT_SMOOTH_TAU, True

  return raw_curv, SHARP_TURN_LAT_SMOOTH_TAU, True
