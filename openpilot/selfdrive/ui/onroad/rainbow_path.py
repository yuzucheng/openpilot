"""Dynamic multi-state Rainbow Road engine for C3 CarrotPilot UI.

Renders a seamless GPU-gradient rainbow path whose color palette, edge rails,
3D perspective chevrons (forward ∧ vs reverse ∨), flow speed/direction, width,
and terminal stop-bar react smoothly to live openpilot longitudinal & lateral
driving states:
  - hard_brake : urgent pulsing scarlet ribbon + thick neon red rails + fast reverse ∨ chevrons
  - brake      : vermilion-crimson tinted rainbow + crisp C3 red rails + reverse ∨ chevrons
  - decel      : amber-orange converging ribbon + amber rails + gentle reverse ∨ chevrons
  - accel      : high-saturation surging rainbow + emerald-cyan rails (cyan-gold on gasPressed) + fast ∧ chevrons
  - cruise     : classic 7-color continuous C3 rainbow + crisp white rails + speed-matched ∧ chevrons (+ far decel lookahead)
  - hold       : calm breathing stop/hold ribbon + breathing red/amber rails + 3D terminal stop bar
  - lat_only   : cool ice-blue to sky-cyan ribbon (MADS / steering-only) + ice-blue rails (red on brake)
  - manual     : minimal translucent silver-white ghost path (soft red rails on brake, soft mint on gas)
"""

from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass
from typing import Any, Sequence

try:
  import numpy as np
except ImportError:  # pragma: no cover - bare host python fallback
  np = None  # type: ignore[assignment]


def _as_pts(pts: Sequence[Sequence[float]]) -> Any:
  if np is not None:
    return np.array(pts, dtype=np.float32)
  return [(float(p[0]), float(p[1])) for p in pts]

# Path modes reserved for the C3 Dynamic Rainbow Road.
DYNAMIC_RAINBOW_PATH_MODE = 16


def _clamp(v: float, lo: float, hi: float) -> float:
  return lo if v < lo else (hi if v > hi else v)


def _lerp(a: float, b: float, t: float) -> float:
  return a + (b - a) * t


def _smoothstep(x: float) -> float:
  c = _clamp(x, 0.0, 1.0)
  return c * c * (3.0 - 2.0 * c)


def _rgb_mix(a: tuple[int, int, int], b: tuple[int, int, int], k: float) -> tuple[int, int, int]:
  kk = _clamp(k, 0.0, 1.0)
  return (
    int(round(a[0] + (b[0] - a[0]) * kk)),
    int(round(a[1] + (b[1] - a[1]) * kk)),
    int(round(a[2] + (b[2] - a[2]) * kk)),
  )


def _hsl_to_rgb(hue_deg: float, sat: float, lit: float) -> tuple[int, int, int]:
  h = (hue_deg % 360.0) / 360.0
  # Python colorsys uses HLS (hue, lightness, saturation)
  r, g, b = colorsys.hls_to_rgb(h, _clamp(lit, 0.0, 1.0), _clamp(sat, 0.0, 1.0))
  return int(round(r * 255.0)), int(round(g * 255.0)), int(round(b * 255.0))


@dataclass(frozen=True)
class RainbowTelemetry:
  v_ego: float = 0.0
  a_ego: float = 0.0
  plan_accel: float = 0.0
  far_plan_accel: float = 0.0
  enabled: bool = False
  lat_active: bool = False
  long_active: bool = False
  brake_lights: bool = False
  brake_pressed: bool = False
  gas_pressed: bool = False
  brake_hold: bool = False
  soft_hold: bool = False
  allow_throttle: bool = True
  x_state: int = 0
  has_lead: bool = False
  lead_d_rel: float = 999.0
  lane_change_dir: str = "none"   # "none" | "left" | "right"
  lane_change_active: bool = False
  active_lane_line: bool = False


@dataclass(frozen=True)
class RailVisual:
  rgb: tuple[int, int, int]
  alpha: float
  thickness: float
  glow_alpha: float
  left_boost: float
  right_boost: float


@dataclass(frozen=True)
class ChevronQuadPair:
  left_quad: np.ndarray   # (4, 2) float32
  right_quad: np.ndarray  # (4, 2) float32
  outline: np.ndarray     # (6, 2) float32
  fill_rgba: tuple[int, int, int, int]
  stroke_rgba: tuple[int, int, int, int]
  stroke_width: float


@dataclass(frozen=True)
class StopBarVisual:
  halo_quad: np.ndarray   # (4, 2) float32
  core_quad: np.ndarray   # (4, 2) float32
  halo_rgba: tuple[int, int, int, int]
  core_rgba: tuple[int, int, int, int]
  outline_rgba: tuple[int, int, int, int]


class RainbowPathDynamics:
  """Stateful smooth dynamics tracker for C3 Dynamic Rainbow Road."""

  def __init__(self) -> None:
    self.mode: str = "cruise"
    self.accel: float = 0.0
    self.far_accel: float = 0.0
    self.hue_phase: float = 0.0
    self.chev_phase: float = 0.0
    self.flow_dir: float = 1.0
    self.pulse_t: float = 0.0

    # Continuous blend weights in [0, 1] for flicker-free transitions
    self.w_hard_brake: float = 0.0
    self.w_brake: float = 0.0
    self.w_decel: float = 0.0
    self.w_accel: float = 0.0
    self.w_hold: float = 0.0
    self.w_lat_only: float = 0.0
    self.w_manual: float = 0.0
    self.w_lc_left: float = 0.0
    self.w_lc_right: float = 0.0

    # Last telemetry flags needed by visual evaluators
    self.gas_pressed: bool = False
    self.brake_signal: bool = False
    self.soft_hold: bool = False
    self.brake_hold: bool = False
    self.signal_stop: bool = False
    self.has_close_lead: bool = False

  def update(self, tel: RainbowTelemetry, dt: float) -> str:
    dt = _clamp(float(dt) if math.isfinite(dt) else 0.05, 0.005, 0.15)
    self.pulse_t += dt

    a_ego = tel.a_ego if math.isfinite(tel.a_ego) else 0.0
    plan_accel = tel.plan_accel if math.isfinite(tel.plan_accel) else 0.0
    far_plan_accel = tel.far_plan_accel if math.isfinite(tel.far_plan_accel) else 0.0
    v_ego = tel.v_ego if math.isfinite(tel.v_ego) else 0.0

    eff_accel = a_ego * 0.65 + plan_accel * 0.35
    k_a = 1.0 - math.exp(-8.5 * dt)
    self.accel = _lerp(self.accel, eff_accel, k_a)
    self.far_accel = _lerp(self.far_accel, far_plan_accel, 1.0 - math.exp(-6.0 * dt))

    engaged = bool(tel.enabled or tel.lat_active or tel.long_active)
    long_on = bool(tel.long_active or (tel.enabled and not (tel.lat_active and not tel.long_active)))
    lat_only = bool(tel.lat_active and not long_on)
    brake_on = bool(tel.brake_lights or tel.brake_pressed)
    signal_stop = tel.x_state in (3, 5)
    signal_slowing = tel.x_state in (3, 5, 6)
    hold_on = bool(
      tel.brake_hold
      or tel.soft_hold
      or (long_on and v_ego < 0.65 and (brake_on or signal_stop))
    )

    self.gas_pressed = bool(tel.gas_pressed)
    self.brake_signal = brake_on
    self.soft_hold = bool(tel.soft_hold)
    self.brake_hold = bool(tel.brake_hold)
    self.signal_stop = bool(signal_stop and tel.v_ego < 1.2)
    self.has_close_lead = bool(tel.has_lead and 0.5 < tel.lead_d_rel < 32.0)

    prev = self.mode
    brake_accel = min(tel.a_ego, self.accel)
    if (
      brake_accel < -1.80
      or (brake_on and brake_accel < -1.50)
      or (prev == "hard_brake" and (brake_accel < -1.30 or (brake_on and brake_accel < -1.15)))
    ):
      next_mode = "hard_brake"
    elif not long_on:
      next_mode = "lat_only" if lat_only else "manual"
    elif hold_on and tel.v_ego < 0.8:
      next_mode = "hold"
    elif (
      brake_on
      or self.accel < -0.35
      or tel.plan_accel < -0.45
      or (not tel.allow_throttle)
      or signal_slowing
      or (prev in ("decel", "brake") and self.accel < -0.20)
    ):
      next_mode = "decel"
    elif (
      tel.gas_pressed
      or self.accel > 0.35
      or tel.plan_accel > 0.45
      or (prev == "accel" and self.accel > 0.20)
    ):
      next_mode = "accel"
    else:
      next_mode = "cruise"

    self.mode = next_mode

    k_w = 1.0 - math.exp(-10.0 * dt)
    self.w_hard_brake = _lerp(self.w_hard_brake, 1.0 if next_mode == "hard_brake" else 0.0, k_w)
    self.w_brake = _lerp(self.w_brake, 1.0 if next_mode == "hard_brake" else 0.0, k_w)
    self.w_decel = _lerp(self.w_decel, 1.0 if next_mode == "decel" else 0.0, k_w)
    self.w_accel = _lerp(self.w_accel, 1.0 if next_mode == "accel" else 0.0, k_w)
    self.w_hold = _lerp(self.w_hold, 1.0 if next_mode == "hold" else 0.0, k_w)
    self.w_lat_only = _lerp(self.w_lat_only, 1.0 if next_mode == "lat_only" else 0.0, k_w)
    self.w_manual = _lerp(self.w_manual, 1.0 if next_mode == "manual" else 0.0, k_w)

    lc_l = 1.0 if (tel.lane_change_active and tel.lane_change_dir == "left") else 0.0
    lc_r = 1.0 if (tel.lane_change_active and tel.lane_change_dir == "right") else 0.0
    self.w_lc_left = _lerp(self.w_lc_left, lc_l, k_w)
    self.w_lc_right = _lerp(self.w_lc_right, lc_r, k_w)

    # Progressive (super-linear) speed-driven forward flow: gentle when slow, increasingly fast at highway speed, 0 when stopped
    v_kph = max(0.0, tel.v_ego * 3.6)
    if v_kph < 0.8 or next_mode == "hold":
      target_speed = 0.0
    else:
      vn = v_kph / 60.0
      target_speed = _clamp(0.16 * vn + 0.84 * (vn ** 1.65), 0.03, 4.2)
    self.flow_dir = _lerp(self.flow_dir, target_speed, 1.0 - math.exp(-9.0 * dt))
    if v_kph < 0.5 and self.flow_dir < 0.02:
      self.flow_dir = 0.0

    self.hue_phase = (self.hue_phase + dt * (90.0 * self.flow_dir)) % 360.0
    self.chev_phase = (self.chev_phase + dt * (5.2 * self.flow_dir)) % 4.10
    return next_mode

  def width_scale(self) -> float:
    return 1.0

  def eval_rgb(self, u: float) -> tuple[int, int, int]:
    """Pure continuous rainbow stretched 3x (105 deg span), scrolling opposite to the forward arrows."""
    hue = (u * 105.0 + self.hue_phase) % 360.0
    return _hsl_to_rgb(hue, 0.88, 0.45)

  def build_ribbon_gradient_stops(self) -> tuple[list[tuple[int, int, int, int]], list[float]]:
    """Build 20-stop silky RGBA gradient along u in [0=near hood, 1=far tip] (MAX_GRADIENT_COLORS = 20)."""
    base_alpha = 0.78
    hold_mode = self.w_hold > 0.5
    n_stops = 20

    rgba_list: list[tuple[int, int, int, int]] = []
    stops: list[float] = []
    for i in range(n_stops):
      u = i / float(n_stops - 1)
      # Keep vivid visibility through mid-to-far range (u <= 0.62), then gently soften to 0.36 floor
      # so the distant path ahead remains clearly legible in daylight instead of disappearing.
      if hold_mode:
        tf = _clamp((u - 0.50) / 0.50, 0.0, 1.0)
        fade_far = 1.0 - 0.38 * (tf * tf * (3.0 - 2.0 * tf))
      else:
        tf = _clamp((u - 0.62) / 0.38, 0.0, 1.0)
        fade_far = 0.42 + 0.58 * (0.5 * (1.0 + math.cos(math.pi * tf)))
      a_mul = fade_far
      if i == n_stops - 1 and not hold_mode:
        # Feather only the final horizon vertex to 0 so the tip stays crisp without a hard cut-off edge.
        a_mul = 0.0

      r, g, b = self.eval_rgb(u)
      a = int(round(_clamp(base_alpha * a_mul, 0.0, 1.0) * 255.0))
      rgba_list.append((r, g, b, a))
      stops.append(round(u, 4))
    return rgba_list, stops

  def rail_visual(self) -> RailVisual:
    """Edge rails share the exact same continuous state color as the interior arrows."""
    lc_pulse = 0.55 + 0.45 * math.sin(self.pulse_t * 9.0)
    return RailVisual(
      rgb=self.arrow_rgb(),
      alpha=0.94,
      thickness=3.4,
      glow_alpha=0.38,
      left_boost=self.w_lc_left * lc_pulse,
      right_boost=self.w_lc_right * lc_pulse,
    )

  def arrow_rgb(self) -> tuple[int, int, int]:
    """Continuous state color for interior forward ∧ arrows:
      - Cruise OFF -> Blue
      - Cruise (0) -> Fresh Green -> Accel (+2.0) -> Deeper Vivid Pure Green
      - Decel / Brake (0 -> -2.5) -> Smooth gradient Yellow -> Orange -> Orange-Red -> Vivid Crimson Red
    """
    pulse_fast = 0.5 + 0.5 * math.sin(self.pulse_t * 13.0)
    a = self.accel
    if self.brake_signal:
      # Braking always enters at least the orange-red zone and deepens smoothly to crimson with stronger decel
      a = min(a, -0.95)
    if self.signal_stop and self.w_hold > 0.3:
      a = min(a, -1.65)

    # Continuous acceleration/deceleration gradient when cruise is ON
    if a >= 0.0:
      # 0.0 (cruise soft green) -> +0.75 (vivid emerald) -> +1.85 (deep saturated pure green)
      if a <= 0.75:
        rgb = _rgb_mix((128, 248, 168), (38, 242, 114), a / 0.75)
      else:
        rgb = _rgb_mix((38, 242, 114), (0, 220, 58), (a - 0.75) / 1.10)
    else:
      # 0.0 -> -0.35 (warm gold) -> -0.90 (amber orange) -> -1.60 (vermilion) -> -2.50 (pure crimson red)
      d = -a
      if d <= 0.35:
        rgb = _rgb_mix((128, 248, 168), (248, 222, 56), d / 0.35)
      elif d <= 0.90:
        rgb = _rgb_mix((248, 222, 56), (255, 146, 24), (d - 0.35) / 0.55)
      elif d <= 1.60:
        rgb = _rgb_mix((255, 146, 24), (255, 62, 38), (d - 0.90) / 0.70)
      else:
        rgb = _rgb_mix((255, 62, 38), (255, 14, 30), (d - 1.60) / 0.90)
      if self.w_hard_brake > 0.2:
        rgb = _rgb_mix(rgb, (255, 76, 82), pulse_fast * 0.22 * self.w_hard_brake)

    # Cruise OFF -> crisp Blue (unless hard-braking!)
    w_cruise_off = _clamp(self.w_manual + self.w_lat_only, 0.0, 1.0) * (1.0 - self.w_hard_brake)
    if w_cruise_off > 0.02:
      rgb = _rgb_mix(rgb, (48, 156, 255), w_cruise_off)
    return rgb

  def build_chevrons(self, left_chain: np.ndarray, right_chain: np.ndarray) -> list[ChevronQuadPair]:
    """Generate 3D perspective-accurate forward-pointing ∧ arrows whose COLOR indicates driving state."""
    m = min(len(left_chain), len(right_chain))
    if m < 5:
      return []

    step = 4.10
    phase = self.chev_phase % step
    pulse_fast = 0.5 + 0.5 * math.sin(self.pulse_t * 13.0)
    ar, ag, ab = self.arrow_rgb()
    is_colored = (self.w_accel + self.w_decel + self.w_hard_brake + self.w_hold + self.w_lat_only + self.w_manual) > 0.25

    def sample_pt(f: float, frac: float) -> tuple[float, float]:
      fc = _clamp(f, 0.0, float(m - 1))
      i0 = int(fc)
      i1 = min(m - 1, i0 + 1)
      k = fc - i0
      lx = float(left_chain[i0][0]) + (float(left_chain[i1][0]) - float(left_chain[i0][0])) * k
      ly = float(left_chain[i0][1]) + (float(left_chain[i1][1]) - float(left_chain[i0][1])) * k
      rx = float(right_chain[i0][0]) + (float(right_chain[i1][0]) - float(right_chain[i0][0])) * k
      ry = float(right_chain[i0][1]) + (float(right_chain[i1][1]) - float(right_chain[i0][1])) * k
      return (lx + (rx - lx) * frac, ly + (ry - ly) * frac)

    chevrons: list[ChevronQuadPair] = []
    span_idx = float(m - 1)
    # Always point forward (+1.0), never flip backward!
    apex_delta = 1.45
    thick_delta = 0.50

    f = phase + 0.50
    while f < span_idx - 0.90 and len(chevrons) < 10:
      f_base = f
      f_tip = f + apex_delta
      f_base_in = f_base - thick_delta
      f_tip_in = f_tip - thick_delta
      f += step

      if f_base_in < 0.15 or f_tip > span_idx - 0.25:
        continue

      fade_near = _clamp((f_base_in - 0.15) / 1.1, 0.0, 1.0)
      fade_far = 0.48 + 0.52 * _clamp((span_idx - 0.25 - f_tip) / max(1.4, span_idx * 0.18), 0.0, 1.0)
      fade = fade_near * fade_far
      if fade < 0.06:
        continue

      p0 = sample_pt(f_base, 0.14)
      p1 = sample_pt(f_tip, 0.50)
      p2 = sample_pt(f_base, 0.86)
      p3 = sample_pt(f_base_in, 0.79)
      p4 = sample_pt(f_tip_in, 0.50)
      p5 = sample_pt(f_base_in, 0.21)

      if abs(p2[0] - p0[0]) < 6.0:
        continue

      left_quad = _as_pts([p5, p0, p1, p4])
      right_quad = _as_pts([p4, p1, p2, p3])
      outline = _as_pts([p0, p1, p2, p3, p4, p5])

      # High-contrast fill + crisp subtle dark/white rim so colored arrows pop over any rainbow hue!
      fill_a = _lerp(0.84, 0.96, max(self.w_brake, self.w_accel, self.w_decel))
      if self.w_hard_brake > 0.3:
        fill_a = _clamp(0.84 + 0.16 * pulse_fast, 0.0, 1.0)
      fa = int(round(_clamp(fill_a * fade, 0.0, 1.0) * 255.0))
      if is_colored:
        # Subtle dark contrast rim keeps red/green/amber arrows razor-sharp even over matching rainbow bands
        sa = int(round(_clamp(0.68 * fade, 0.0, 1.0) * 255.0))
        stroke_rgba = (14, 20, 32, sa)
        sw = 2.2 if self.w_hard_brake > 0.4 else 1.8
      else:
        sa = int(round(_clamp(0.45 * fade, 0.0, 1.0) * 255.0))
        stroke_rgba = (18, 26, 40, sa)
        sw = 1.4

      chevrons.append(ChevronQuadPair(
        left_quad=left_quad,
        right_quad=right_quad,
        outline=outline,
        fill_rgba=(ar, ag, ab, fa),
        stroke_rgba=stroke_rgba,
        stroke_width=sw,
      ))

    return chevrons

  def build_stop_bar(self, left_chain: np.ndarray, right_chain: np.ndarray) -> StopBarVisual | None:
    """Build a 3D glowing terminal stop-bar at the far tip when holding or braking behind a close lead."""
    show_alpha = max(
      self.w_hold,
      0.92 if self.signal_stop else 0.0,
      self.w_brake * 0.85 if self.has_close_lead else 0.0,
    )
    if show_alpha < 0.22 or len(left_chain) < 3 or len(right_chain) < 3:
      return None

    lx_t, ly_t = float(left_chain[-1][0]), float(left_chain[-1][1])
    rx_t, ry_t = float(right_chain[-1][0]), float(right_chain[-1][1])
    width_px = math.hypot(rx_t - lx_t, ry_t - ly_t)
    if width_px < 18.0:
      return None

    # Tangent back along path for bar depth
    lx_p, ly_p = float(left_chain[-2][0]), float(left_chain[-2][1])
    rx_p, ry_p = float(right_chain[-2][0]), float(right_chain[-2][1])
    bx = 0.5 * (lx_p + rx_p) - 0.5 * (lx_t + rx_t)
    by = 0.5 * (ly_p + ry_p) - 0.5 * (ly_t + ry_t)
    back_len = math.hypot(bx, by)
    ux, uy = (0.0, 1.0) if back_len < 1e-3 else (bx / back_len, by / back_len)

    bar_h = _clamp(width_px * 0.055, 5.0, 18.0)
    halo_h = bar_h * 2.4
    sx, sy = rx_t - lx_t, ry_t - ly_t
    le_x, le_y = lx_t - sx * 0.05, ly_t - sy * 0.05
    re_x, re_y = rx_t + sx * 0.05, ry_t + sy * 0.05
    lh_x, lh_y = lx_t - sx * 0.12, ly_t - sy * 0.12
    rh_x, rh_y = rx_t + sx * 0.12, ry_t + sy * 0.12

    core_quad = _as_pts([
      (le_x - ux * (bar_h * 0.45), le_y - uy * (bar_h * 0.45)),
      (re_x - ux * (bar_h * 0.45), re_y - uy * (bar_h * 0.45)),
      (re_x + ux * (bar_h * 0.55), re_y + uy * (bar_h * 0.55)),
      (le_x + ux * (bar_h * 0.55), le_y + uy * (bar_h * 0.55)),
    ])
    halo_quad = _as_pts([
      (lh_x - ux * (halo_h * 0.5), lh_y - uy * (halo_h * 0.5)),
      (rh_x - ux * (halo_h * 0.5), rh_y - uy * (halo_h * 0.5)),
      (rh_x + ux * (halo_h * 0.5), rh_y + uy * (halo_h * 0.5)),
      (lh_x + ux * (halo_h * 0.5), lh_y + uy * (halo_h * 0.5)),
    ])

    pulse = 0.5 + 0.5 * math.sin(self.pulse_t * (12.0 if self.w_hard_brake > 0.3 else 4.2))
    is_red = self.signal_stop or self.w_brake > 0.25 or self.brake_signal or self.brake_hold
    r, g, b = (255, 52, 66) if is_red else (255, 196, 58)
    halo_a = int(round(_clamp((0.22 + 0.16 * pulse) * show_alpha, 0.0, 1.0) * 255.0))
    core_a = int(round(_clamp((0.80 + 0.18 * pulse) * show_alpha, 0.0, 1.0) * 255.0))
    out_a = int(round(_clamp(0.75 * show_alpha, 0.0, 1.0) * 255.0))

    return StopBarVisual(
      halo_quad=halo_quad,
      core_quad=core_quad,
      halo_rgba=(r, g, b, halo_a),
      core_rgba=(r, g, b, core_a),
      outline_rgba=(255, 255, 255, out_a),
    )


def _safe_int(val, default: int = 0) -> int:
  if val is None:
    return default
  raw = getattr(val, 'raw', val)
  try:
    return int(raw)
  except (TypeError, ValueError):
    return default


def extract_rainbow_telemetry(sm, acceleration_x: Sequence[float] | np.ndarray | None = None) -> RainbowTelemetry:
  """Extract live C3 telemetry from SubMaster safely (tolerant of real SubMaster & mocked messages)."""
  valid_map = getattr(sm, 'valid', None)

  def _sm_get(key: str):
    if valid_map is not None:
      try:
        is_valid = bool(valid_map.get(key, False)) if hasattr(valid_map, 'get') else bool(valid_map[key])
      except Exception:
        is_valid = False
      if not is_valid:
        return None
    try:
      return sm[key]
    except Exception:
      return None

  car_state = _sm_get('carState')
  selfdrive = _sm_get('selfdriveState')
  lp = _sm_get('longitudinalPlan')
  car_ctrl = _sm_get('carControl')
  radar = _sm_get('radarState')
  model = _sm_get('modelV2')
  controls = _sm_get('controlsState')

  v_ego = float(getattr(car_state, 'vEgo', 0.0) or 0.0)
  a_ego = float(getattr(car_state, 'aEgo', 0.0) or 0.0)
  enabled = bool(getattr(selfdrive, 'enabled', False))

  lat_active = getattr(car_ctrl, 'latActive', None)
  long_active = getattr(car_ctrl, 'longActive', None)
  if lat_active is None:
    lat_active = enabled
  if long_active is None:
    long_active = enabled

  accels = getattr(lp, 'accels', None) if lp is not None else None
  if accels is not None and len(accels) > 0:
    plan_accel = float(accels[0])
    far_slice = [float(accels[i]) for i in range(2, len(accels))] if len(accels) > 2 else [plan_accel]
    far_plan_accel = min(far_slice)
  elif acceleration_x is not None and len(acceleration_x) > 0:
    plan_accel = float(acceleration_x[0])
    far_slice = [float(acceleration_x[i]) for i in range(2, len(acceleration_x))] if len(acceleration_x) > 2 else [plan_accel]
    far_plan_accel = min(far_slice)
  else:
    plan_accel = a_ego
    far_plan_accel = a_ego

  lead_one = getattr(radar, 'leadOne', None) if radar is not None else None
  has_lead = bool(getattr(lead_one, 'status', False)) if lead_one is not None else False
  lead_d_rel = float(getattr(lead_one, 'dRel', 999.0)) if has_lead else 999.0

  meta = getattr(model, 'meta', None) if model is not None else None
  lc_state = getattr(meta, 'laneChangeState', None) if meta is not None else None
  lc_dir_raw = str(getattr(meta, 'laneChangeDirection', 'none') or 'none').lower()
  lc_state_str = str(lc_state or 'off').lower()
  lc_active = ('off' not in lc_state_str) and lc_state_str not in ('', 'none', '0')
  if 'left' in lc_dir_raw:
    lc_dir = 'left'
  elif 'right' in lc_dir_raw:
    lc_dir = 'right'
  elif lc_active and bool(getattr(car_state, 'leftBlinker', False)):
    lc_dir = 'left'
  elif lc_active and bool(getattr(car_state, 'rightBlinker', False)):
    lc_dir = 'right'
  else:
    lc_dir = 'none'

  return RainbowTelemetry(
    v_ego=v_ego,
    a_ego=a_ego,
    plan_accel=plan_accel,
    far_plan_accel=far_plan_accel,
    enabled=enabled,
    lat_active=bool(lat_active),
    long_active=bool(long_active),
    brake_lights=bool(getattr(car_state, 'brakeLights', False)),
    brake_pressed=bool(getattr(car_state, 'brakePressed', False)),
    gas_pressed=bool(getattr(car_state, 'gasPressed', False)),
    brake_hold=bool(getattr(car_state, 'brakeHoldActive', False)),
    soft_hold=_safe_int(getattr(car_state, 'softHoldActive', 0)) > 0,
    allow_throttle=bool(getattr(lp, 'allowThrottle', True)) if lp is not None else True,
    x_state=_safe_int(getattr(lp, 'xState', 0)) if lp is not None else 0,
    has_lead=has_lead,
    lead_d_rel=lead_d_rel,
    lane_change_dir=lc_dir,
    lane_change_active=lc_active,
    active_lane_line=bool(getattr(controls, 'activeLaneLine', False)) if controls is not None else False,
  )
