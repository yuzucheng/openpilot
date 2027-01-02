"""Branch-exclusive Style A HUD: Neo-Cockpit Floating Glass (C3 2160x1080).

Design principles:
- Renders inside HudRenderer's existing OverlayLayer(1) FBO — zero extra FBOs,
  zero blur shaders, minimal 2D primitives + one cached 220x380 car silhouette PNG.
- Zero-omission parity with CarrotPilot / egpucp / amapnavi HUD signals:
  * Top-Left: Unified Navigation TBT + merged Lane Guidance island (turn icon +
    ATC fill, title, distance, ETA, remaining distance, SDI/road name, and
    integrated lane recommendation arrows at the bottom of the same card;
    auto-hides when neither nav nor lane info is active).
  * Top-Center: Traffic light capsule (native trafficState/trafficStateCarrot,
    signal pause/assist, plus optional multi-arrow countdown from /dev/shm) +
    NOA/ATC status pill, cleanly above 4-corner BSD & radar panel (draw_bsd_panel).
  * Top-Right (flush right, standalone Exp button removed): Date/Time (ShowDateTime),
    full eGPU telemetry & delivery/recovery/compile badge (+ big_model_badge below),
    and 4-up C3 hardware tiles (CPU / MEM / DISK / VOLT, ShowDeviceState).
  * Bottom-Left: Core Driving Island (Real-time speed, cruise MAX, GB red-ring
    limit + CAM distance, deceleration override / curve-ramp-junction / live lead
    radar summary, bidirectional accel/brake bar, gear, gap 4-bar, driving mode,
    C3 green / phone blue GPS, N/M, E-count, ROUTE).
  * Bottom-Right: High-precision top-down car silhouette (neo_car_top.png) flanked
    by 4-wheel TPMS (auto bar/psi), rear BSD amber glow arcs, and full-card
    interactive Experimental Mode toggle.

Switchable at runtime (cached every 2s) via env BRANCH_HUD_STYLE or
/data/params/d/BranchHudStyle: "neo_a" (default on test branch) or "classic".
"""
from __future__ import annotations

import json
import math
import os
import time

import pyray as rl

from openpilot.selfdrive.carrot.deceleration_source import format_vehicle_navi_junction
from openpilot.selfdrive.modeld.egpu_telemetry import format_hud_telemetry, read_egpu_telemetry
from openpilot.selfdrive.ui.amapnavi_overlay import (
  BLIND_FRONT,
  BLIND_REAR,
  BLIND_SOLID_LINE,
  BLINKER_LEFT,
  BLINKER_RIGHT,
  DEVICE_LIDAR,
  SHOOT_FLAG,
  _front_blind,
  _radar_side_leads,
  _stock_blindspots,
  ext_state_from,
  icon_color,
  read_amapnavi,
)
from openpilot.selfdrive.ui.big_model_badge import draw as draw_model_progress
from openpilot.selfdrive.ui.carrot_gps_badge import phone_gps_active
from openpilot.selfdrive.ui.signal_status import draw_signal_assist, draw_signal_pause, signal_detection_paused
from openpilot.selfdrive.ui.ui_state import UIStatus, ui_state
from openpilot.system.hardware.usbgpu import usbgpu_badge_state
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.text_draw import draw_text_ui_style
from openpilot.system.ui.lib.text_measure import measure_text_cached

STYLE_PARAM_PATH = "/data/params/d/BranchHudStyle"
DEFAULT_BRANCH_HUD_STYLE = "neo_a"
STYLE_REFRESH_S = 2.0
TL_SHM_PATH = "/dev/shm/c3_traffic_light.json"
TL_SHM_REFRESH_S = 0.25
TL_SHM_MAX_AGE_S = 1.8

KM_TO_MILE = 0.621371
PSI_TO_BAR = 0.06894757
TPMS_LOW_PSI = 31.0

# Palette (translucent dark frosted aesthetic, zero shader blur overhead)
GLASS_BG = rl.Color(15, 21, 32, 198)
GLASS_BG_STRONG = rl.Color(12, 17, 26, 214)
GLASS_BORDER = rl.Color(255, 255, 255, 54)
GLASS_BORDER_ACTIVE = rl.Color(52, 211, 153, 185)
GLASS_BORDER_EXP = rl.Color(245, 175, 45, 235)
GLASS_BORDER_CAM = rl.Color(248, 113, 113, 225)
TILE_BG = rl.Color(255, 255, 255, 18)

TEXT_PRIMARY = rl.Color(255, 255, 255, 255)
TEXT_MUTED = rl.Color(190, 204, 222, 215)
TEXT_DIM = rl.Color(148, 163, 184, 210)

EMERALD = rl.Color(52, 211, 153, 255)
EMERALD_BG = rl.Color(16, 185, 129, 64)
EMERALD_SOLID = rl.Color(22, 163, 74, 235)
CYAN = rl.Color(56, 225, 248, 255)
CYAN_BG = rl.Color(14, 165, 233, 56)
BLUE = rl.Color(96, 165, 250, 255)
BLUE_BG = rl.Color(59, 130, 246, 72)
AMBER = rl.Color(251, 191, 36, 255)
AMBER_BG = rl.Color(245, 158, 11, 66)
ORANGE = rl.Color(249, 115, 22, 245)
RED = rl.Color(248, 113, 113, 255)
RED_SOLID = rl.Color(239, 68, 68, 240)
RED_BG = rl.Color(220, 38, 38, 72)
LAVENDER = rl.Color(199, 125, 255, 255)
LAVENDER_BG = rl.Color(168, 85, 247, 66)

_DECAL_LABEL_ZH = {
  "eco": "ECO 节能",
  "vturn": "弯道降速",
  "curve": "弯道降速",
  "ramp": "匝道降速",
  "cam": "测速降速",
  "sdi": "测速降速",
  "nav": "导航降速",
  "navi": "导航降速",
  "ext": "外挂限速",
  "turn": "路口降速",
  "bump": "减速带",
}

_style_cache = (0.0, DEFAULT_BRANCH_HUD_STYLE)


def branch_hud_style(now: float | None = None) -> str:
  """Return active branch HUD style ('neo_a' or 'classic'), cached every 2s."""
  env_style = os.environ.get("BRANCH_HUD_STYLE")
  if env_style is not None:
    s = env_style.strip().lower()
    return s or DEFAULT_BRANCH_HUD_STYLE

  global _style_cache
  t = time.monotonic() if now is None else now
  if t - _style_cache[0] < STYLE_REFRESH_S:
    return _style_cache[1]

  style = DEFAULT_BRANCH_HUD_STYLE
  try:
    if os.path.exists(STYLE_PARAM_PATH):
      with open(STYLE_PARAM_PATH, encoding="utf-8") as f:
        raw = f.read().strip().lower()
      if raw in ("neo_a", "classic"):
        style = raw
  except Exception:
    pass
  _style_cache = (t, style)
  return style


def is_neo_hud_active(rect_width: float = 2160.0) -> bool:
  return rect_width >= 1200.0 and branch_hud_style() == "neo_a"


class NeoCockpitHud:
  """Style A: Neo-Cockpit Floating Glass HUD renderer for C3."""

  def __init__(self):
    self._car_tex = None
    try:
      self._car_tex = gui_app.texture("images/neo_car_top.png")
    except Exception:
      self._car_tex = None
    self._tl_shm_t = 0.0
    self._tl_shm: dict | None = None
    self._navi_tl_t = 0.0
    self._navi_tl: dict | None = None
    self._tmp_rect = rl.Rectangle(0.0, 0.0, 0.0, 0.0)

  @staticmethod
  def is_enabled(rect: rl.Rectangle) -> bool:
    return is_neo_hud_active(rect.width)

  # ------------------------------------------------------------------ Geometry
  def tpms_card_rect(self, rect: rl.Rectangle, show_tpms: int) -> rl.Rectangle:
    """Bottom-Right TPMS + Experimental Mode interactive car card bounds."""
    w = 372.0 if show_tpms > 0 else 196.0
    h = 282.0 if show_tpms > 0 else 228.0
    return rl.Rectangle(rect.x + rect.width - w - 24.0, rect.y + rect.height - h - 22.0, w, h)

  def cruise_anim_target(self, rect: rl.Rectangle) -> tuple[float, float, int]:
    """Target center (x, y, font_size) inside Bottom-Left MAX cruise pill."""
    x0 = rect.x + 24.0
    y0 = rect.y + rect.height - 286.0 - 22.0
    return x0 + 444.0, y0 + 68.0, 44

  # ------------------------------------------------------------------ Cache Key
  def cache_key(self, hud) -> tuple:
    sm = ui_state.sm
    exp_mode = False
    exp_pressed = False
    try:
      exp_mode = bool(hud._exp_button._held_or_actual_mode())
      exp_pressed = bool(hud._exp_button.is_pressed)
    except Exception:
      pass

    a_bucket = 0
    lead_key = None
    try:
      a_bucket = int(round(float(sm["carState"].aEgo) * 4.0))
    except Exception:
      pass
    try:
      lead = sm["radarState"].leadOne
      if lead.status:
        lead_key = (int(round(float(lead.dRel) * 2.0)), int(round(float(lead.vRel) * 2.0)))
    except Exception:
      pass

    tl_shm = self._read_tl_shm()
    tl_key = None
    if tl_shm is not None:
      tl_key = (tl_shm.get("state"), tl_shm.get("countdown"), tuple(tl_shm.get("arrows_key", ())))
    navi_tl = self._read_navi_tl()
    navi_tl_key = (navi_tl["lamp"], navi_tl["remain"]) if navi_tl is not None else None

    blinker_key = (False, False, 0)
    try:
      cs = sm["carState"]
      view = read_amapnavi(sm)
      ext_b = view.ext_blinker if view is not None else 0
      blinker_key = (bool(cs.leftBlinker), bool(cs.rightBlinker), int(ext_b))
    except Exception:
      pass

    bsd_key = None
    try:
      view = read_amapnavi(sm)
      stock = _stock_blindspots(sm)
      front = _front_blind(sm)
      leads = _radar_side_leads(sm)
      bsd_key = (
        stock["left"], stock["right"], front["left"], front["right"],
        round(leads["left"][1], 1) if leads["left"][0] else None,
        round(leads["right"][1], 1) if leads["right"][0] else None,
        view.blind("left") if view else 0,
        view.blind("right") if view else 0,
        {k: round(v[1], 1) for k, v in view.distances.items() if v[0]} if view else None,
      )
      if bsd_key[-1] is not None:
        bsd_key = bsd_key[:-1] + (tuple(sorted(bsd_key[-1].items())),)
    except Exception:
      pass

    cm = None
    try:
      cm = sm["carrotMan"]
    except Exception:
      pass
    nav_key = None
    if cm is not None:
      try:
        nav_key = (
          int(cm.xTurnInfo),
          int(cm.xDistToTurn),
          int(cm.nGoPosDist) // 50,
          int(cm.nGoPosTime) // 15,
          int(cm.xSpdLimit),
          int(cm.xSpdDist) // 10,
          int(cm.nRoadLimitSpeed),
          str(cm.atcType or ""),
          str(cm.desiredSource or ""),
          int(round(float(cm.desiredSpeed))),
        )
      except Exception:
        pass

    return (
      "neo_a",
      int(round(hud.speed)),
      int(round(hud.set_speed)) if hud.is_cruise_set else -1,
      exp_mode,
      exp_pressed,
      a_bucket,
      lead_key,
      tl_key,
      navi_tl_key,
      blinker_key,
      bsd_key,
      nav_key,
      hud._show_device_state,
      hud._show_date_time,
      hud._show_tpms,
      hud._longitudinal_personality,
      hud._date_time_text,
      hud._cpu_temp_text,
      hud._memory_usage_text,
    )

  # ------------------------------------------------------------------ Shared Data Helpers
  def _read_tl_shm(self) -> dict | None:
    now = time.monotonic()
    if now - self._tl_shm_t < TL_SHM_REFRESH_S:
      return self._tl_shm
    self._tl_shm_t = now
    try:
      if not os.path.exists(TL_SHM_PATH):
        self._tl_shm = None
        return None
      st = os.stat(TL_SHM_PATH)
      if time.time() - st.st_mtime > TL_SHM_MAX_AGE_S:
        self._tl_shm = None
        return None
      with open(TL_SHM_PATH, encoding="utf-8") as f:
        data = json.load(f)
      if not isinstance(data, dict):
        self._tl_shm = None
        return None
      arrows = data.get("arrows") or {}
      arrows_key = tuple(sorted((str(k), str(v)) for k, v in arrows.items())) if isinstance(arrows, dict) else ()
      data["arrows_key"] = arrows_key
      self._tl_shm = data
      return data
    except Exception:
      self._tl_shm = None
      return None

  def _read_navi_tl(self) -> dict | None:
    """Read AmapNavi 7714 traffic light + countdown from params_memory ('TrafficLight')."""
    now = time.monotonic()
    if now - self._navi_tl_t < TL_SHM_REFRESH_S:
      return self._navi_tl
    self._navi_tl_t = now
    try:
      pm = getattr(ui_state, "params_memory", None)
      if pm is None:
        self._navi_tl = None
        return None
      raw = pm.get("TrafficLight", encoding="utf-8")
      if not raw:
        self._navi_tl = None
        return None
      d = json.loads(raw)
      lamp = str(d.get("lamp", "")).strip().lower()
      remain = int(d.get("remain", 0))
      ts = float(d.get("ts", 0.0))
      if not lamp or remain <= 0:
        self._navi_tl = None
        return None
      age = (now - ts) if ts > 0.0 else 0.0
      if age > 4.0 or age < -2.0:
        self._navi_tl = None
        return None
      live_remain = max(1, int(round(remain - max(0.0, age))))
      self._navi_tl = {"lamp": lamp, "remain": live_remain, "distance": int(d.get("distance", 0) or 0)}
      return self._navi_tl
    except Exception:
      self._navi_tl = None
      return None

  @staticmethod
  def _draw_vector_arrow(kind: str, cx: float, cy: float, size: float, color: rl.Color) -> None:
    """Pure Raylib geometric arrows (zero font glyph dependency)."""
    s = size * 0.5
    th = max(2.5, size * 0.14)
    if kind == "straight":
      rl.draw_line_ex(rl.Vector2(cx, cy + s), rl.Vector2(cx, cy - s * 0.55), th, color)
      rl.draw_triangle(
        rl.Vector2(cx, cy - s),
        rl.Vector2(cx - s * 0.58, cy - s * 0.15),
        rl.Vector2(cx + s * 0.58, cy - s * 0.15),
        color,
      )
    elif kind == "left":
      rl.draw_line_ex(rl.Vector2(cx + s * 0.35, cy + s), rl.Vector2(cx + s * 0.35, cy - s * 0.25), th, color)
      rl.draw_line_ex(rl.Vector2(cx + s * 0.35, cy - s * 0.25), rl.Vector2(cx - s * 0.45, cy - s * 0.25), th, color)
      rl.draw_triangle(
        rl.Vector2(cx - s * 0.95, cy - s * 0.25),
        rl.Vector2(cx - s * 0.20, cy + s * 0.28),
        rl.Vector2(cx - s * 0.20, cy - s * 0.78),
        color,
      )
    elif kind == "right":
      rl.draw_line_ex(rl.Vector2(cx - s * 0.35, cy + s), rl.Vector2(cx - s * 0.35, cy - s * 0.25), th, color)
      rl.draw_line_ex(rl.Vector2(cx - s * 0.35, cy - s * 0.25), rl.Vector2(cx + s * 0.45, cy - s * 0.25), th, color)
      rl.draw_triangle(
        rl.Vector2(cx + s * 0.95, cy - s * 0.25),
        rl.Vector2(cx + s * 0.20, cy - s * 0.78),
        rl.Vector2(cx + s * 0.20, cy + s * 0.28),
        color,
      )
    elif kind == "turn_left":
      # Horizontal bold left turn-signal arrow
      rl.draw_line_ex(rl.Vector2(cx + s * 0.85, cy), rl.Vector2(cx - s * 0.20, cy), th * 1.4, color)
      rl.draw_triangle(
        rl.Vector2(cx - s * 0.95, cy),
        rl.Vector2(cx - s * 0.05, cy + s * 0.72),
        rl.Vector2(cx - s * 0.05, cy - s * 0.72),
        color,
      )
    elif kind == "turn_right":
      # Horizontal bold right turn-signal arrow
      rl.draw_line_ex(rl.Vector2(cx - s * 0.85, cy), rl.Vector2(cx + s * 0.20, cy), th * 1.4, color)
      rl.draw_triangle(
        rl.Vector2(cx + s * 0.95, cy),
        rl.Vector2(cx + s * 0.05, cy - s * 0.72),
        rl.Vector2(cx + s * 0.05, cy + s * 0.72),
        color,
      )
    elif kind == "up":
      rl.draw_line_ex(rl.Vector2(cx, cy + s * 0.75), rl.Vector2(cx, cy - s * 0.35), th, color)
      rl.draw_triangle(
        rl.Vector2(cx, cy - s * 0.85),
        rl.Vector2(cx - s * 0.55, cy),
        rl.Vector2(cx + s * 0.55, cy),
        color,
      )
    elif kind == "down":
      rl.draw_line_ex(rl.Vector2(cx, cy - s * 0.75), rl.Vector2(cx, cy + s * 0.35), th, color)
      rl.draw_triangle(
        rl.Vector2(cx, cy + s * 0.85),
        rl.Vector2(cx + s * 0.55, cy),
        rl.Vector2(cx - s * 0.55, cy),
        color,
      )

  def _draw_box(self, x: float, y: float, w: float, h: float, fill: rl.Color,
                border: rl.Color | None = None, radius: float = 22.0, thickness: float = 2.0) -> None:
    if w <= 0 or h <= 0:
      return
    roundness = max(0.0, min(1.0, (2.0 * radius) / max(1.0, min(w, h))))
    r = self._tmp_rect
    r.x, r.y, r.width, r.height = float(x), float(y), float(w), float(h)
    rl.draw_rectangle_rounded(r, roundness, 12, fill)
    if border is not None and thickness > 0:
      rl.draw_rectangle_rounded_lines_ex(r, roundness, 12, float(thickness), border)

  def _draw_text(self, text: str, x: float, y: float, size: float, color: rl.Color,
                 font, align: str = "left_top", border_width: float = 1.0, shadow_offset: float = 2.0) -> None:
    if not text:
      return
    draw_text_ui_style(
      text, x, y, size, color,
      font=font,
      border_width=border_width,
      shadow_offset=shadow_offset,
      align=align,
      y_offset=0.0,
    )

  def _draw_chip(self, text: str, x: float, y: float, h: float, fill: rl.Color,
                 text_color: rl.Color, font, font_size: float = 22.0,
                 border: rl.Color | None = None, pad_x: float = 12.0, min_w: float = 0.0) -> float:
    tw = measure_text_cached(font, text, font_size).x
    w = max(min_w, tw + pad_x * 2.0)
    self._draw_box(x, y, w, h, fill, border=border, radius=10.0, thickness=1.5 if border else 0.0)
    self._draw_text(text, x + w * 0.5, y + h * 0.5, font_size, text_color, font,
                    align="center", border_width=0.8, shadow_offset=1.5)
    return w

  # ------------------------------------------------------------------ Master Paint
  def paint(self, hud, rect: rl.Rectangle) -> None:
    # Subtle top vignette for high daylight readability
    rl.draw_rectangle_gradient_v(
      int(rect.x), int(rect.y), int(rect.width), 200,
      rl.Color(0, 0, 0, 120), rl.BLANK,
    )

    # Top-Left: Unified Navigation TBT + merged Lane Guidance card
    if hud.is_cruise_available:
      self._draw_top_left_navigation_merged(hud, rect)

    self._draw_top_center_tl_and_status(hud, rect)
    top_right_bottom = self._draw_top_right_hw_and_egpu(hud, rect)

    # Bottom-Left: Core Driving Island (Speed / Cruise / Limit / Status)
    if hud.is_cruise_available:
      self._draw_bottom_left_driving_island(hud, rect)

    # Bottom-Right: TPMS + Interactive Experimental Mode Car Card
    self._draw_bottom_right_tpms_car(hud, rect)

    # Optional debug plot (ShowPlotMode > 0)
    hud._plot_renderer.paint(rect, hud._font_display)

    # Big model download / reboot badge (only draws when active)
    if top_right_bottom > 0:
      draw_model_progress(rect, hud._font_semi_bold)

    # Frosted 4-Corner BSD & Radar Sub-Capsule cleanly below Top-Center capsule
    self._draw_top_center_bsd_capsule(hud, rect)

  # ------------------------------------------------------------------ 1. Bottom-Left Core Driving Island
  def _draw_bottom_left_driving_island(self, hud, rect: rl.Rectangle) -> None:
    sm = ui_state.sm
    w = 536.0
    h = 286.0
    x0 = rect.x + 24.0
    y0 = rect.y + rect.height - h - 22.0

    x_spd_limit, x_sign_type, road_limit_speed = hud._get_speed_limit_info()
    x_spd_dist = 0
    try:
      x_spd_dist = int(sm["carrotMan"].xSpdDist)
    except Exception:
      x_spd_dist = 0

    cam_detected = x_spd_limit > 0 and x_sign_type not in (22, 4)
    if cam_detected and hud._blink_timer <= 8:
      card_border = GLASS_BORDER_CAM
      card_bg = rl.Color(42, 16, 20, 210)
    elif ui_state.status == UIStatus.ENGAGED:
      card_border = GLASS_BORDER_ACTIVE
      card_bg = GLASS_BG
    else:
      card_border = GLASS_BORDER
      card_bg = GLASS_BG

    self._draw_box(x0, y0, w, h, card_bg, border=card_border, radius=24.0, thickness=2.0)

    # -- Current Speed (huge bold) + Unit --
    cur_speed = 123 if hud._debug_speed_panel else int(round(hud.speed))
    speed_str = str(cur_speed)
    self._draw_text(speed_str, x0 + 26.0, y0 + 14.0, 114.0, TEXT_PRIMARY,
                    hud._font_bold, align="left_top", border_width=2.0, shadow_offset=4.0)
    unit_str = tr("km/h") if ui_state.is_metric else tr("mph")
    speed_w = measure_text_cached(hud._font_bold, speed_str, 114.0).x
    self._draw_text(unit_str, min(x0 + 42.0 + speed_w, x0 + 236.0), y0 + 106.0, 23.0, TEXT_MUTED,
                    hud._font_display, align="left_bottom", border_width=1.0, shadow_offset=2.0)

    # -- Cruise MAX Pill (top-right of island) --
    pill_x, pill_y, pill_w, pill_h = x0 + 312.0, y0 + 18.0, 202.0, 60.0
    if hud._engaged and hud.is_cruise_set:
      set_v = float(hud.set_speed) * (1.0 if ui_state.is_metric else KM_TO_MILE)
      cruise_str = str(int(round(set_v)))
      pill_bg, pill_bd, max_col = EMERALD_BG, EMERALD, EMERALD
    elif hud.is_cruise_set:
      set_v = float(hud.set_speed) * (1.0 if ui_state.is_metric else KM_TO_MILE)
      cruise_str = str(int(round(set_v)))
      pill_bg, pill_bd, max_col = TILE_BG, GLASS_BORDER, TEXT_MUTED
    else:
      cruise_str = "--"
      pill_bg, pill_bd, max_col = TILE_BG, GLASS_BORDER, TEXT_DIM

    self._draw_box(pill_x, pill_y, pill_w, pill_h, pill_bg, border=pill_bd, radius=14.0, thickness=2.0)
    self._draw_text(tr("MAX"), pill_x + 16.0, pill_y + pill_h * 0.5, 22.0, max_col,
                    hud._font_semi_bold, align="left_center", border_width=0.8, shadow_offset=1.5)
    self._draw_text(cruise_str, pill_x + pill_w - 18.0, pill_y + pill_h * 0.5, 44.0, TEXT_PRIMARY,
                    hud._font_bold, align="right_center", border_width=1.2, shadow_offset=2.0)

    # -- GB Red-Ring Speed Limit + CAM Distance (below MAX pill) --
    disp_limit = 0
    is_cam = x_spd_limit > 0 and x_sign_type != 22
    if is_cam:
      disp_limit = int(x_spd_limit if ui_state.is_metric else (x_spd_limit * KM_TO_MILE + 0.5))
    elif road_limit_speed > 0:
      disp_limit = int(road_limit_speed if ui_state.is_metric else (road_limit_speed * KM_TO_MILE + 0.5))

    if disp_limit > 0:
      cx, cy, rad = int(x0 + 344.0), int(y0 + 118.0), 30.0
      overspeed = hud.speed > disp_limit + 2.0
      ring_col = AMBER if (is_cam and hud._blink_timer > 8) else RED_SOLID
      rl.draw_circle(cx, cy, rad, rl.WHITE)
      rl.draw_ring(rl.Vector2(cx, cy), rad - 6.5, rad, 0.0, 360.0, 28, ring_col)
      lim_fs = 28.0 if disp_limit < 100 else 23.0
      self._draw_text(str(disp_limit), cx, cy, lim_fs, rl.Color(17, 24, 39, 255),
                      hud._font_bold, align="center", border_width=0.0, shadow_offset=0.0)

      info_x = x0 + 386.0
      if is_cam:
        self._draw_text("测速 CAM", info_x, y0 + 92.0, 19.0, RED, hud._font_display, align="left_top")
        dist_txt = hud._format_turn_distance_text(x_spd_dist) if x_spd_dist > 0 else "前方测速"
        self._draw_text(dist_txt, info_x, y0 + 116.0, 26.0, AMBER, hud._font_bold, align="left_top")
      else:
        self._draw_text("道路限速", info_x, y0 + 92.0, 19.0, TEXT_DIM, hud._font_display, align="left_top")
        st_txt = "已超速" if overspeed else "限速内"
        st_col = RED if overspeed else EMERALD
        self._draw_text(st_txt, info_x, y0 + 118.0, 23.0, st_col, hud._font_display, align="left_top")

    # -- Middle Telemetry Strip: Decel Override / Curve-Ramp-Junction / Lead Vehicle --
    self._draw_middle_telemetry_strip(hud, x0 + 22.0, y0 + 158.0, w - 44.0, 36.0)

    # -- Bidirectional Accel / Brake Energy Bar --
    self._draw_accel_bar(x0 + 22.0, y0 + 203.0, w - 44.0, 9.0)

    # -- Bottom Status Row: Gear + Gap 4-Bars + Mode + GPS + N/M + E + ROUTE --
    row_y = y0 + 222.0
    row_h = 46.0

    # Gear Box
    gear = hud._get_gear_text()
    gear_bg = EMERALD_SOLID if hud._engaged else rl.Color(51, 65, 85, 220)
    self._draw_box(x0 + 22.0, row_y, 48.0, row_h, gear_bg, border=rl.Color(255, 255, 255, 160), radius=11.0, thickness=1.5)
    self._draw_text(gear, x0 + 46.0, row_y + row_h * 0.5, 32.0, TEXT_PRIMARY, hud._font_bold, align="center")

    # Gap Number + 4 Vertical Bars
    gap = hud._get_cruise_gap()
    gx = x0 + 80.0
    self._draw_box(gx, row_y, 98.0, row_h, TILE_BG, border=GLASS_BORDER, radius=11.0, thickness=1.2)
    self._draw_text("跟车", gx + 10.0, row_y + 7.0, 14.0, TEXT_DIM, hud._font_display, align="left_top", border_width=0.5, shadow_offset=1.0)
    self._draw_text(str(gap), gx + 24.0, row_y + 22.0, 22.0, TEXT_PRIMARY, hud._font_bold, align="center_top", border_width=0.8, shadow_offset=1.0)
    bar_x = gx + 50.0
    for i in range(4):
      by = row_y + row_h - 8.0 - (i + 1) * 7.5
      bar_col = EMERALD if i < max(0, min(gap, 4)) else rl.Color(255, 255, 255, 42)
      self._draw_box(bar_x, by, 38.0, 5.5, bar_col, radius=2.5, thickness=0.0)

    # Right-side Compact Chips (Mode, GPS, N/M, E-count, ROUTE)
    cx = x0 + 188.0
    mode_text, mode_color = hud._get_driving_mode_text_and_color()
    if mode_text:
      m_fill = rl.Color(mode_color.r, mode_color.g, mode_color.b, 85)
      cx += self._draw_chip(mode_text, cx, row_y + 4.0, 38.0, m_fill, TEXT_PRIMARY,
                            hud._font_display, font_size=21.0, border=mode_color, pad_x=10.0) + 7.0

    # GPS (C3 native green takes priority over phone blue)
    if hud._gps_has_fix():
      cx += self._draw_chip("GPS", cx, row_y + 4.0, 38.0, EMERALD_BG, EMERALD,
                            hud._font_semi_bold, font_size=20.0, border=EMERALD, pad_x=9.0) + 7.0
    elif phone_gps_active():
      cx += self._draw_chip("GPS", cx, row_y + 4.0, 38.0, BLUE_BG, BLUE,
                            hud._font_semi_bold, font_size=20.0, border=BLUE, pad_x=9.0) + 7.0

    # Active Carrot N / M
    active_carrot = hud._get_active_carrot()
    if active_carrot >= 2:
      cx += self._draw_chip("N", cx, row_y + 4.0, 38.0, EMERALD_SOLID, TEXT_PRIMARY,
                            hud._font_bold, font_size=22.0, pad_x=10.0, min_w=36.0) + 6.0
    elif active_carrot >= 1:
      cx += self._draw_chip("M", cx, row_y + 4.0, 38.0, rl.Color(37, 99, 235, 235), TEXT_PRIMARY,
                            hud._font_bold, font_size=22.0, pad_x=10.0, min_w=36.0) + 6.0

    # AmapNavi External Client Count E{n}
    ext_cnt = ext_state_from(sm)
    e_fill = EMERALD_SOLID if ext_cnt > 0 else rl.Color(200, 48, 48, 225)
    cx += self._draw_chip(f"E{ext_cnt}", cx, row_y + 4.0, 38.0, e_fill, TEXT_PRIMARY,
                          hud._font_bold, font_size=21.0, pad_x=8.0, min_w=42.0) + 6.0

    # Route Active Chip (only if fits cleanly inside card)
    if hud._get_nav_path_vertex_count() > 1 and cx + 66.0 <= x0 + w - 12.0:
      self._draw_chip("RTE", cx, row_y + 4.0, 38.0, CYAN_BG, CYAN,
                      hud._font_semi_bold, font_size=19.0, border=CYAN, pad_x=8.0)

  def _draw_middle_telemetry_strip(self, hud, x: float, y: float, w: float, h: float) -> None:
    sm = ui_state.sm
    ov = hud._set_speed_override.compute(sm, float(hud.set_speed))

    # 1. Active speed override / deceleration source
    if ov.active:
      ov_spd = float(ov.speed_kph) * (1.0 if ui_state.is_metric else KM_TO_MILE)
      raw_lbl = str(ov.label or "").strip().lower()
      zh_lbl = _DECAL_LABEL_ZH.get(raw_lbl, ov.label or "控速")
      if ov.speed_color_mode == 1:
        bg, bd, fg = EMERALD_BG, EMERALD, EMERALD
      elif ov.speed_color_mode == 3:
        bg, bd, fg = LAVENDER_BG, LAVENDER, LAVENDER
      else:
        bg, bd, fg = AMBER_BG, AMBER, AMBER
      self._draw_box(x, y, w, h, bg, border=bd, radius=10.0, thickness=1.5)
      self._draw_text(f"控速: {zh_lbl}", x + 14.0, y + h * 0.5, 21.0, fg, hud._font_display, align="left_center")
      self._draw_text(f"目标 {int(round(ov_spd))}", x + w - 14.0, y + h * 0.5, 22.0, TEXT_PRIMARY,
                      hud._font_bold, align="right_center")
      return

    # 2. Vehicle-navi curve / ramp / junction hint
    curve_speed = 0.0
    curve_is_ramp = False
    junction_badge = ""
    try:
      cm = sm["carrotMan"]
      curve_speed = float(getattr(cm, "vehicleNaviCurveCurrentSpeed", 0.0))
      curve_is_ramp = bool(getattr(cm, "vehicleNaviCurveIsRamp", False))
      junction_badge = format_vehicle_navi_junction(
        int(getattr(cm, "vehicleNaviJunctionType", 0) or 0),
        int(getattr(cm, "vehicleNaviJunctionSide", 0) or 0),
        float(getattr(cm, "vehicleNaviJunctionDistance", 0) or 0),
      )
    except Exception:
      pass

    if 0.0 < curve_speed < 250.0 or junction_badge:
      self._draw_box(x, y, w, h, LAVENDER_BG, border=LAVENDER, radius=10.0, thickness=1.5)
      left_txt = junction_badge or ("前方匝道" if curve_is_ramp else "前方弯道")
      self._draw_text(left_txt, x + 14.0, y + h * 0.5, 21.0, LAVENDER, hud._font_display, align="left_center")
      if 0.0 < curve_speed < 250.0:
        disp_c = curve_speed if ui_state.is_metric else curve_speed * KM_TO_MILE
        self._draw_text(f"建议 {int(round(disp_c))}", x + w - 14.0, y + h * 0.5, 21.0, TEXT_PRIMARY,
                        hud._font_bold, align="right_center")
      return

    # 3. Live Lead Vehicle Radar Telemetry (extra branch clarity)
    try:
      lead = sm["radarState"].leadOne
      if lead.status:
        d_rel = float(lead.dRel)
        v_rel_kph = float(lead.vRel) * (3.6 if ui_state.is_metric else 2.236936)
        v_lead_kph = float(lead.vLead) * (3.6 if ui_state.is_metric else 2.236936)
        self._draw_box(x, y, w, h, rl.Color(14, 116, 144, 52), border=rl.Color(56, 225, 248, 120), radius=10.0, thickness=1.2)
        self._draw_text(f"前车 {d_rel:.1f}m · {int(round(max(0.0, v_lead_kph)))}km/h",
                        x + 14.0, y + h * 0.5, 20.0, TEXT_PRIMARY, hud._font_display, align="left_center")
        dv_col = AMBER if v_rel_kph < -3.0 else (EMERALD if v_rel_kph > 2.0 else TEXT_MUTED)
        self._draw_text(f"dV {v_rel_kph:+.0f}", x + w - 14.0, y + h * 0.5, 20.0, dv_col,
                        hud._font_semi_bold, align="right_center")
        return
    except Exception:
      pass

    # 4. Quiet Cruise / Lateral Torque Readout
    torque_str = ""
    try:
      out = abs(float(sm["controlsState"].lateralControlState.torqueState.output))
      if hud._engaged:
        torque_str = f"扭矩 {int(round(min(1.0, out) * 100))}%"
    except Exception:
      pass
    self._draw_box(x, y, w, h, TILE_BG, radius=10.0, thickness=0.0)
    self._draw_text("前方畅通" if hud._engaged else "智驾待机", x + 14.0, y + h * 0.5, 20.0,
                    TEXT_MUTED, hud._font_display, align="left_center")
    if torque_str:
      self._draw_text(torque_str, x + w - 14.0, y + h * 0.5, 20.0, CYAN,
                      hud._font_semi_bold, align="right_center")

  def _draw_accel_bar(self, x: float, y: float, w: float, h: float) -> None:
    a_ego = 0.0
    try:
      a_ego = float(ui_state.sm["carState"].aEgo)
    except Exception:
      pass
    self._draw_box(x, y, w, h, rl.Color(255, 255, 255, 32), radius=h * 0.5, thickness=0.0)
    mid_x = x + w * 0.5
    norm = max(-1.0, min(1.0, a_ego / 2.5))
    fill_w = abs(norm) * (w * 0.5)
    if fill_w >= 2.0:
      if norm > 0:
        self._draw_box(mid_x, y, fill_w, h, EMERALD, radius=h * 0.5, thickness=0.0)
      else:
        self._draw_box(mid_x - fill_w, y, fill_w, h, RED_SOLID, radius=h * 0.5, thickness=0.0)
    rl.draw_rectangle(int(mid_x - 1), int(y - 1), 2, int(h + 2), rl.Color(255, 255, 255, 190))

  # ------------------------------------------------------------------ 2. Top-Center Traffic Light + Status + Turn Signals
  def _draw_top_center_tl_and_status(self, hud, rect: rl.Rectangle) -> None:
    sm = ui_state.sm
    center_x = rect.x + rect.width * 0.5
    y0 = rect.y + 20.0
    h = 68.0

    # Gather traffic light items: (arrow_kind_or_none, text, bg, fg)
    paused = signal_detection_paused(sm)
    tl_state = hud._get_traffic_state()
    tl_carrot = hud._get_traffic_state_carrot()
    tl_shm = self._read_tl_shm()
    navi_tl = self._read_navi_tl()

    tl_items: list[tuple[str | None, str, rl.Color, rl.Color]] = []
    if paused:
      tl_items.append((None, "信号暂停", TILE_BG, TEXT_MUTED))
    else:
      # 1) Multi-arrow vision + countdown from /dev/shm (highest detail)
      if tl_shm is not None:
        arrows = tl_shm.get("arrows")
        countdown = tl_shm.get("countdown")
        cd_s = f" {int(countdown):02d}s" if isinstance(countdown, (int, float)) and 0 < countdown <= 199 else ""
        if isinstance(arrows, dict) and arrows:
          for k, lbl in (("straight", "直行"), ("left", "左转"), ("right", "右转")):
            st = str(arrows.get(k, "")).lower()
            if st == "green":
              tl_items.append((k, f"{lbl}{cd_s}", EMERALD_BG, EMERALD))
            elif st == "red":
              tl_items.append((k, f"{lbl}{cd_s}", RED_BG, RED))
            elif st == "yellow":
              tl_items.append((k, f"{lbl}{cd_s}", AMBER_BG, AMBER))
        elif tl_shm.get("state") in ("red", "green", "yellow"):
          st = tl_shm["state"]
          if st == "green":
            tl_items.append(("straight", f"直行{cd_s}", EMERALD_BG, EMERALD))
          elif st == "red":
            tl_items.append(("straight", f"红灯{cd_s}", RED_BG, RED))
          else:
            tl_items.append(("straight", f"黄灯{cd_s}", AMBER_BG, AMBER))

      # 2) AmapNavi 7714 TrafficLight countdown from params_memory
      if not tl_items and navi_tl is not None:
        lamp = navi_tl["lamp"]
        sec_s = f" {navi_tl['remain']:02d}s"
        if lamp == "green":
          tl_items.append(("straight", f"直行{sec_s}", EMERALD_BG, EMERALD))
        elif lamp == "red":
          tl_items.append(("straight", f"红灯{sec_s}", RED_BG, RED))
        elif lamp == "left":
          tl_items.append(("left", f"左转{sec_s}", EMERALD_BG, EMERALD))
        elif lamp == "right":
          tl_items.append(("right", f"右转{sec_s}", EMERALD_BG, EMERALD))
        elif lamp == "uturn":
          tl_items.append(("left", f"掉头{sec_s}", AMBER_BG, AMBER))

      # 3) Native Carrot / Vision trafficState fallback (1=red, 2=green, 3=left green)
      if not tl_items:
        if tl_carrot == 1 or tl_state == 1:
          tl_items.append((None, "红灯停" if tl_carrot == 1 else "前方红灯", RED_BG, RED))
        elif tl_carrot == 2 or tl_state == 2:
          tl_items.append((None, "绿灯行" if tl_carrot == 2 else "前方绿灯", EMERALD_BG, EMERALD))
        elif tl_state == 3:
          tl_items.append(("left", "左转绿灯", EMERALD_BG, EMERALD))

    # Driving engagement / ATC status text
    atc_type = ""
    try:
      atc_type = str(sm["carrotMan"].atcType or "")
    except Exception:
      pass
    if ui_state.status == UIStatus.ENGAGED:
      st_txt = "ATC 变道中" if atc_type and "prepare" not in atc_type else (
        "ATC 准备变道" if "prepare" in atc_type else "NOA 已激活"
      )
      st_bg, st_col = EMERALD_BG, EMERALD
    elif ui_state.status == UIStatus.OVERRIDE:
      st_txt, st_bg, st_col = "人工接管", AMBER_BG, AMBER
    else:
      st_txt, st_bg, st_col = "智驾待机", TILE_BG, TEXT_MUTED

    # Measure total capsule width
    pad = 18.0
    gap = 10.0
    show_tl_label = bool(tl_items) and not paused
    lbl_w = measure_text_cached(hud._font_display, "红绿灯", 20.0).x if show_tl_label else 0.0
    item_widths: list[float] = []
    for akind, txt, _, _ in tl_items:
      aw = 24.0 if akind is not None else 0.0
      item_widths.append(measure_text_cached(hud._font_display, txt, 24.0).x + 26.0 + aw)
    st_w = measure_text_cached(hud._font_display, st_txt, 22.0).x + 26.0

    has_icon = paused or (not show_tl_label and (tl_state in (1, 2) or tl_carrot in (1, 2)))
    icon_w = 48.0 if has_icon else 0.0
    total_w = (pad * 2.0 + icon_w + (lbl_w + gap if show_tl_label else 0.0) +
               st_w + sum(item_widths) + gap * (len(item_widths) + (1 if has_icon else 0)))
    total_w = max(210.0, min(total_w, 820.0))

    x0 = center_x - total_w * 0.5
    self._draw_box(x0, y0, total_w, h, GLASS_BG, border=GLASS_BORDER, radius=22.0, thickness=1.5)

    cur_x = x0 + pad
    cy = y0 + h * 0.5
    if has_icon:
      icx = cur_x + 20.0
      if paused:
        draw_signal_pause(icx, cy, 20.0)
      else:
        if tl_carrot == 1 or tl_state == 1:
          hud._draw_texture_rect(hud._traffic_red_icon, icx - 20.0, cy - 20.0, 40.0, 40.0)
        elif tl_carrot == 2 or tl_state == 2:
          hud._draw_texture_rect(hud._traffic_green_icon, icx - 20.0, cy - 20.0, 40.0, 40.0)
        draw_signal_assist(sm, icx, cy, 21.0)
      cur_x += icon_w + gap

    if show_tl_label:
      self._draw_text("红绿灯", cur_x, cy, 20.0, TEXT_MUTED, hud._font_display, align="left_center")
      cur_x += lbl_w + gap

    for (akind, txt, bg, fg), iw in zip(tl_items, item_widths):
      self._draw_box(cur_x, y0 + 11.0, iw, 46.0, bg, border=fg, radius=12.0, thickness=1.6)
      if akind is not None:
        self._draw_vector_arrow(akind, cur_x + 20.0, cy, 22.0, fg)
        self._draw_text(txt, cur_x + 36.0, cy, 24.0, fg, hud._font_bold, align="left_center",
                        border_width=0.8, shadow_offset=1.5)
      else:
        self._draw_text(txt, cur_x + iw * 0.5, cy, 24.0, fg, hud._font_bold, align="center",
                        border_width=0.8, shadow_offset=1.5)
      cur_x += iw + gap

    self._draw_chip(st_txt, cur_x, y0 + 12.0, 44.0, st_bg, st_col, hud._font_display,
                    font_size=22.0, border=st_col, pad_x=13.0)

    # Left / Right Vehicle Turn Signal Lamps flanking the Top-Center capsule
    left_on = False
    right_on = False
    try:
      cs = sm["carState"]
      left_on = bool(cs.leftBlinker)
      right_on = bool(cs.rightBlinker)
    except Exception:
      pass
    try:
      view = read_amapnavi(sm)
      if view is not None:
        left_on = left_on or (view.ext_blinker == BLINKER_LEFT)
        right_on = right_on or (view.ext_blinker == BLINKER_RIGHT)
    except Exception:
      pass

    blink_bright = hud._blink_timer <= 8
    lamp_w, lamp_h = 68.0, 56.0
    lamp_y = y0 + (h - lamp_h) * 0.5
    if left_on:
      lx = x0 - lamp_w - 12.0
      l_fill = rl.Color(22, 163, 74, 215 if blink_bright else 75)
      l_bd = EMERALD if blink_bright else rl.Color(52, 211, 153, 120)
      l_col = rl.Color(255, 255, 255, 255 if blink_bright else 135)
      self._draw_box(lx, lamp_y, lamp_w, lamp_h, l_fill, border=l_bd, radius=16.0, thickness=2.0)
      self._draw_vector_arrow("turn_left", lx + lamp_w * 0.5, cy, 32.0, l_col)
    if right_on:
      rx = x0 + total_w + 12.0
      r_fill = rl.Color(22, 163, 74, 215 if blink_bright else 75)
      r_bd = EMERALD if blink_bright else rl.Color(52, 211, 153, 120)
      r_col = rl.Color(255, 255, 255, 255 if blink_bright else 135)
      self._draw_box(rx, lamp_y, lamp_w, lamp_h, r_fill, border=r_bd, radius=16.0, thickness=2.0)
      self._draw_vector_arrow("turn_right", rx + lamp_w * 0.5, cy, 32.0, r_col)

  # ------------------------------------------------------------------ 2b. Frosted 4-Corner BSD & Radar Sub-Capsule
  def _draw_top_center_bsd_capsule(self, hud, rect: rl.Rectangle) -> None:
    # Preserve /tmp/shoot screenshot trigger from amapnavi_overlay
    if os.path.exists(SHOOT_FLAG):
      try:
        os.remove(SHOOT_FLAG)
        rl.take_screenshot(f"/tmp/shot_{int(time.time() * 1000)}.png")
      except Exception:
        pass

    sm = ui_state.sm
    view = read_amapnavi(sm)
    stock = _stock_blindspots(sm)
    front = _front_blind(sm)
    leads = _radar_side_leads(sm)

    has_view = view is not None and (
      view.blind("left") or view.blind("right") or view.left_device or view.right_device or view.has_distance
    )
    has_any = (has_view or stock["left"] or stock["right"] or front["left"] or front["right"]
               or leads["left"][0] or leads["right"][0])
    if not has_any:
      return

    center_x = rect.x + rect.width * 0.5
    w = 640.0
    h = 68.0
    x0 = center_x - w * 0.5
    y0 = rect.y + 98.0
    cy = y0 + h * 0.5

    self._draw_box(x0, y0, w, h, GLASS_BG, border=GLASS_BORDER, radius=20.0, thickness=1.5)
    self._draw_text("四角盲区 / BSD", center_x, cy, 18.0, TEXT_DIM, hud._font_display, align="center")

    def _side_info(side: str):
      f_key, r_key = ("lf", "lb") if side == "left" else ("rf", "rb")
      f_valid, f_dist = (view.distances.get(f_key, (0, 0.0)) if view is not None else (0, 0.0))
      r_valid, r_dist = (view.distances.get(r_key, (0, 0.0)) if view is not None else (0, 0.0))
      if not f_valid and leads[side][0]:
        f_valid, f_dist = 1, leads[side][1]
      blind = view.blind(side) if view is not None else 0
      dev = view.device(side) if view is not None else 0
      solid = bool(blind & BLIND_SOLID_LINE)
      return f_valid, f_dist, r_valid, r_dist, blind, dev, solid

    def _draw_side_badge(cx: float, side: str, blind: int, dev: int) -> None:
      rad = 18.0
      if blind & ~BLIND_SOLID_LINE:
        rl.draw_circle(int(cx), int(cy), rad, icon_color(blind))
        rl.draw_circle_lines(int(cx), int(cy), rad, AMBER)
        if blind & BLIND_FRONT:
          self._draw_vector_arrow("up", cx, cy, 18.0, TEXT_PRIMARY)
        elif blind & BLIND_REAR:
          self._draw_vector_arrow("down", cx, cy, 18.0, AMBER)
      elif stock[side]:
        rl.draw_circle(int(cx), int(cy), rad, RED_SOLID)
        rl.draw_circle_lines(int(cx), int(cy), rad, AMBER)
        self._draw_vector_arrow("down", cx, cy, 18.0, AMBER)
      elif front[side]:
        rl.draw_circle(int(cx), int(cy), rad, AMBER)
        self._draw_vector_arrow("up", cx, cy, 18.0, RED_SOLID)
      elif (dev & DEVICE_LIDAR) or leads[side][0]:
        ring_col = BLUE if (dev & DEVICE_LIDAR) else AMBER
        rl.draw_circle(int(cx), int(cy), rad, rl.Color(59, 130, 246, 55))
        rl.draw_ring(rl.Vector2(cx, cy), rad - 4.5, rad, 0.0, 360.0, 24, ring_col)
        rl.draw_circle_lines(int(cx), int(cy), 7.0, ring_col)

    # Left side
    lf_ok, lf_d, lb_ok, lb_d, l_bl, l_dev, l_solid = _side_info("left")
    if lf_ok:
      col = RED if lf_d < 4.0 else AMBER
      self._draw_text(f"左前 {lf_d:.1f}m", x0 + 148.0, y0 + 19.0, 19.0, col, hud._font_semi_bold, align="right_center")
    if lb_ok:
      col = RED if lb_d < 4.0 else AMBER
      self._draw_text(f"左后 {lb_d:.1f}m", x0 + 148.0, y0 + 48.0, 19.0, col, hud._font_semi_bold, align="right_center")
    _draw_side_badge(x0 + 178.0, "left", l_bl, l_dev)
    if l_solid:
      self._draw_box(x0 + 210.0, y0 + 12.0, 6.0, h - 24.0, AMBER, radius=3.0, thickness=0.0)

    # Right side
    rf_ok, rf_d, rb_ok, rb_d, r_bl, r_dev, r_solid = _side_info("right")
    if r_solid:
      self._draw_box(x0 + w - 216.0, y0 + 12.0, 6.0, h - 24.0, AMBER, radius=3.0, thickness=0.0)
    _draw_side_badge(x0 + w - 178.0, "right", r_bl, r_dev)
    if rf_ok:
      col = RED if rf_d < 4.0 else AMBER
      self._draw_text(f"右前 {rf_d:.1f}m", x0 + w - 148.0, y0 + 19.0, 19.0, col, hud._font_semi_bold, align="left_center")
    if rb_ok:
      col = RED if rb_d < 4.0 else AMBER
      self._draw_text(f"右后 {rb_d:.1f}m", x0 + w - 148.0, y0 + 48.0, 19.0, col, hud._font_semi_bold, align="left_center")

  # ------------------------------------------------------------------ 3. Top-Right Hardware, Date/Time & eGPU
  def _egpu_badge_info(self) -> tuple[str, str, rl.Color] | None:
    if not (getattr(ui_state, "jetlink_badge", None) or getattr(ui_state, "usbgpu_delivery_badge", None) or
            ui_state.usbgpu_present or ui_state.usbgpu_active or
            ui_state.usbgpu_loading or ui_state.usbgpu_startup_failed):
      return None

    state = usbgpu_badge_state(ui_state.usbgpu_compiled, ui_state.usbgpu_loading,
                               ui_state.usbgpu_active, ui_state.usbgpu_startup_failed,
                               ui_state.usbgpu_compile_pending)
    text = "eGPU REBOOT" if state == "compile_pending" else "eGPU ERROR" if state == "error" else "eGPU"
    if (getattr(ui_state, "usbgpu_delivery_badge", None) and
        not (ui_state.usbgpu_active or ui_state.usbgpu_loading or ui_state.usbgpu_startup_failed)):
      text, state = ui_state.usbgpu_delivery_badge
    if getattr(ui_state, "jetlink_badge", None) and not ui_state.usbgpu_active:
      text, state = ui_state.jetlink_badge
    if getattr(ui_state, "usbgpu_recovery_badge", None) and not ui_state.usbgpu_active:
      text, state = ui_state.usbgpu_recovery_badge

    color_map = {
      "active": EMERALD,
      "loading": AMBER,
      "error": RED,
      "compile_pending": ORANGE,
      "not_compiled": ORANGE,
      "ready": TEXT_PRIMARY,
    }
    col = color_map.get(state, TEXT_PRIMARY)
    sub = ""
    if state == "active":
      hud_tel = format_hud_telemetry(read_egpu_telemetry())
      if hud_tel is not None:
        text, sub, thermal_level = hud_tel
        if thermal_level == "hot":
          col = RED
        elif thermal_level == "warm":
          col = ORANGE
    return text, sub, col

  def _draw_top_right_hw_and_egpu(self, hud, rect: rl.Rectangle) -> float:
    show_dt = hud._show_date_time > 0
    if show_dt:
      hud._refresh_date_time_text(time.localtime())
    egpu = self._egpu_badge_info()
    show_hw = hud._show_device_state > 0

    if not (show_dt or egpu is not None or show_hw):
      return 0.0

    w = 520.0
    pad_x = 20.0
    pad_y = 16.0
    rows_h = 0.0
    gap = 10.0
    if show_dt:
      rows_h += 46.0
    if egpu is not None:
      rows_h += (44.0 if rows_h == 0 else gap + 44.0)
    if show_hw:
      rows_h += (68.0 if rows_h == 0 else gap + 68.0)

    h = pad_y * 2.0 + rows_h
    x0 = rect.x + rect.width - w - 24.0
    y0 = rect.y + 20.0

    self._draw_box(x0, y0, w, h, GLASS_BG, border=GLASS_BORDER, radius=22.0, thickness=1.8)

    cur_y = y0 + pad_y
    if show_dt:
      if hud._show_date_time in (1, 2):
        self._draw_text(hud._date_time_text, x0 + pad_x, cur_y + 23.0, 42.0, TEXT_PRIMARY,
                        hud._font_bold, align="left_center", border_width=1.2, shadow_offset=2.0)
      if hud._show_date_time in (1, 3):
        align_dt = "right_center" if hud._show_date_time == 1 else "left_center"
        dt_x = (x0 + w - pad_x) if hud._show_date_time == 1 else (x0 + pad_x)
        self._draw_text(hud._date_text, dt_x, cur_y + 25.0, 24.0, TEXT_MUTED,
                        hud._font_display, align=align_dt, border_width=1.0, shadow_offset=1.5)
      cur_y += 46.0 + gap

    if egpu is not None:
      e_text, e_sub, e_col = egpu
      e_bg = rl.Color(e_col.r, e_col.g, e_col.b, 46)
      self._draw_box(x0 + pad_x, cur_y, w - pad_x * 2.0, 44.0, e_bg, border=e_col, radius=11.0, thickness=1.5)
      rl.draw_circle(int(x0 + pad_x + 16.0), int(cur_y + 22.0), 6.0, e_col)
      self._draw_text(e_text, x0 + pad_x + 30.0, cur_y + 22.0, 20.0, e_col,
                      hud._font_display, align="left_center", border_width=0.8, shadow_offset=1.5)
      if e_sub:
        self._draw_text(e_sub, x0 + w - pad_x - 12.0, cur_y + 22.0, 19.0, TEXT_PRIMARY,
                        hud._font_semi_bold, align="right_center", border_width=0.8, shadow_offset=1.5)
      cur_y += 44.0 + gap

    if show_hw:
      inner_w = w - pad_x * 2.0
      cell_gap = 8.0
      cell_w = (inner_w - cell_gap * 3.0) / 4.0
      cpu_hot = hud._cpu_temp > 80.0 and hud._blink_timer <= 8
      mem_hi = hud._memory_usage > 85 and hud._blink_timer <= 8
      volt_low = 0.1 < hud._voltage < 11.8
      items = [
        ("CPU", hud._cpu_temp_text, RED_SOLID if cpu_hot else TILE_BG, TEXT_PRIMARY if cpu_hot else EMERALD),
        ("MEM", hud._memory_usage_text, RED_SOLID if mem_hi else TILE_BG, TEXT_PRIMARY if mem_hi else EMERALD),
        ("DISK", hud._disk_usage_text, TILE_BG, TEXT_PRIMARY),
        ("VOLT", hud._voltage_text, AMBER_BG if volt_low else TILE_BG, AMBER if volt_low else BLUE),
      ]
      for idx, (k, v, bg, vcol) in enumerate(items):
        cx = x0 + pad_x + idx * (cell_w + cell_gap)
        self._draw_box(cx, cur_y, cell_w, 68.0, bg, radius=11.0, thickness=0.0)
        self._draw_text(k, cx + cell_w * 0.5, cur_y + 10.0, 15.0, TEXT_DIM,
                        hud._font_semi_bold, align="center_top", border_width=0.5, shadow_offset=1.0)
        self._draw_text(v, cx + cell_w * 0.5, cur_y + 34.0, 24.0, vcol,
                        hud._font_bold, align="center_top", border_width=0.8, shadow_offset=1.5)

    return y0 + h

  # ------------------------------------------------------------------ 4. Top-Left Unified Navigation + Merged Lane Arrows (Compact Square-Icon Layout)
  def _draw_top_left_navigation_merged(self, hud, rect: rl.Rectangle) -> None:
    tbt = hud._get_turn_info_hud_data()
    tbt_visible = (tbt["n_go_pos_dist"] > 0 and tbt["n_go_pos_time"] > 0) or (
      tbt["x_turn_info"] > 0 and tbt["x_dist_to_turn"] > 0
    )
    lane_info = hud._get_lane_info_hud_data()
    lane_visible = lane_info is not None

    if not (tbt_visible or lane_visible):
      return

    x0 = rect.x + 24.0
    y0 = rect.y + 20.0
    card_w = min(560.0, rect.width * 0.28)
    has_sdi = bool(tbt["sdi_descr"])
    tbt_section_h = (158.0 if has_sdi else 132.0) if tbt_visible else 0.0
    lane_section_h = 84.0 if lane_visible else 0.0
    divider_h = 10.0 if (tbt_visible and lane_visible) else 0.0
    total_h = tbt_section_h + divider_h + lane_section_h

    self._draw_box(x0, y0, card_w, total_h, GLASS_BG, border=GLASS_BORDER, radius=24.0, thickness=1.8)

    if tbt_visible:
      x_turn = tbt["x_turn_info"]
      atc_type = tbt["atc_type"]
      # Sleek square rounded turn-icon box (matches compact reference proportions)
      icon_box_x = x0 + 18.0
      icon_box_y = y0 + 18.0
      icon_box_s = 94.0
      if atc_type:
        ic_bg = rl.Color(22, 163, 74, 150) if "prepare" in atc_type else EMERALD_SOLID
        ic_bd = rl.Color(134, 239, 172, 230)
      else:
        ic_bg = rl.Color(22, 163, 74, 210) if x_turn > 0 else TILE_BG
        ic_bd = rl.Color(134, 239, 172, 215) if x_turn > 0 else GLASS_BORDER
      self._draw_box(icon_box_x, icon_box_y, icon_box_s, icon_box_s, ic_bg, border=ic_bd, radius=20.0, thickness=2.0)

      if x_turn > 0:
        hud._draw_turn_icon(x_turn, int(icon_box_x + icon_box_s * 0.5), int(icon_box_y + icon_box_s * 0.5), 76)

      rx = icon_box_x + icon_box_s + 20.0
      # Row 1: Huge emerald turn distance on left + ATC chip on right
      dist_txt = hud._format_turn_distance_text(tbt["x_dist_to_turn"])
      if dist_txt:
        self._draw_text(dist_txt, rx, y0 + 14.0, 44.0, EMERALD, hud._font_bold, align="left_top",
                        border_width=1.2, shadow_offset=2.0)
      if atc_type:
        atc_lbl = "ATC 准备变道" if "prepare" in atc_type else "ATC 变道中"
        atc_w = measure_text_cached(hud._font_display, atc_lbl, 18.0).x + 22.0
        self._draw_chip(atc_lbl, x0 + card_w - 18.0 - atc_w, y0 + 22.0, 32.0,
                        EMERALD_BG, EMERALD, hud._font_display, font_size=18.0, border=EMERALD, pad_x=11.0)

      # Row 2: Road name / TBT title
      title_txt = tbt["tbt_main_text"] or tbt["road_name"]
      if title_txt:
        self._draw_text(title_txt, rx, y0 + 62.0, 25.0, TEXT_PRIMARY, hud._font_display, align="left_top")

      # Row 3: Compact combined remaining distance + ETA on one clean muted line
      go_dist_txt = hud._format_go_pos_distance_text(tbt["n_go_pos_dist"])
      eta_txt = hud._format_eta_text(tbt["n_go_pos_time"])
      meta_parts = [p for p in (f"剩 {go_dist_txt}" if go_dist_txt else "", eta_txt) if p]
      if meta_parts:
        self._draw_text(" · ".join(meta_parts), rx, y0 + 96.0, 19.0, TEXT_MUTED, hud._font_display, align="left_top")

      # Optional Row 4: SDI speed camera / traffic monitor green pill when active
      if has_sdi:
        self._draw_chip(tbt["sdi_descr"], rx, y0 + 122.0, 28.0, EMERALD_SOLID, TEXT_PRIMARY,
                        hud._font_display, font_size=18.0, pad_x=10.0)

    if tbt_visible and lane_visible:
      div_y = int(y0 + tbt_section_h + 3.0)
      rl.draw_rectangle(int(x0 + 18.0), div_y, int(card_w - 36.0), 1, rl.Color(255, 255, 255, 36))

    if lane_visible:
      lane_y = y0 + tbt_section_h + divider_h
      count = lane_info["count"]
      turn_info = lane_info["turn_info"]
      available = lane_info["available"]
      etc_info = lane_info["etc_info"]

      lanes_area_x = x0 + 18.0
      lanes_area_w = card_w - 172.0
      gap = 8.0
      cell_w = min(56.0, (lanes_area_w - gap * max(0, count - 1)) / max(1, count))
      cell_h = 60.0
      cell_y = lane_y + (lane_section_h - cell_h) * 0.5 - 2.0

      for idx in range(count):
        avail_val = available[idx] if idx < len(available) else 0
        turn_code = turn_info[idx] if idx < len(turn_info) else None
        etc_val = etc_info[idx] if idx < len(etc_info) else 0
        is_available = (turn_code is not None and 0 < turn_code <= 0x3F and
                        0 < avail_val <= 0x3F and not (avail_val & ~turn_code))
        if is_available and 0 <= etc_val <= 0xFF and (etc_val & 0x80):
          fill = rl.Color(34, 197, 94, 215)
          outline = rl.Color(134, 239, 172, 245)
          arrow_col = TEXT_PRIMARY
        elif is_available:
          fill = rl.Color(59, 130, 246, 195)
          outline = rl.Color(147, 197, 253, 240)
          arrow_col = TEXT_PRIMARY
        else:
          fill = rl.Color(71, 85, 105, 145)
          outline = rl.Color(148, 163, 184, 150)
          arrow_col = rl.Color(203, 213, 225, 155)

        cx = lanes_area_x + idx * (cell_w + gap)
        self._draw_box(cx, cell_y, cell_w, cell_h, fill, border=outline, radius=11.0, thickness=1.8)
        if turn_code is None:
          arrow_col = rl.Color(arrow_col.r, arrow_col.g, arrow_col.b, min(arrow_col.a, 140))
        hud._draw_lane_arrow(turn_code, cx + cell_w * 0.5, cell_y + cell_h * 0.5, min(cell_w, cell_h) * 0.62, arrow_col)

      self._draw_text(f"推荐 -/{count} 道", x0 + card_w - 20.0, lane_y + lane_section_h * 0.5 - 2.0,
                      22.0, TEXT_PRIMARY, hud._font_semi_bold, align="right_center")

  # ------------------------------------------------------------------ 5. Bottom-Right TPMS + Interactive Exp Car Card
  @staticmethod
  def _format_tpms(psi: float) -> tuple[str, str, rl.Color, bool]:
    if psi < 5.0 or psi > 60.0:
      return "--", "bar" if ui_state.is_metric else "psi", TEXT_DIM, False
    is_low = psi < TPMS_LOW_PSI
    col = RED if is_low else TEXT_PRIMARY
    if ui_state.is_metric:
      return f"{psi * PSI_TO_BAR:.1f}", "bar", col, is_low
    return f"{round(psi):.0f}", "psi", col, is_low

  @staticmethod
  def _draw_bsd_glow_arc(cx: float, cy: float, radius: float, start_deg: float, end_deg: float) -> None:
    """Soft glowing amber rear blind-spot arc hugging the car silhouette."""
    for extra_r, alpha in ((6.0, 55), (3.0, 115), (0.0, 235)):
      rl.draw_ring(
        rl.Vector2(cx, cy),
        radius - 2.5 - extra_r * 0.35,
        radius + 2.5 + extra_r * 0.55,
        start_deg,
        end_deg,
        18,
        rl.Color(245, 158, 11, alpha),
      )

  def _draw_bottom_right_tpms_car(self, hud, rect: rl.Rectangle) -> None:
    sm = ui_state.sm
    show_tpms = hud._show_tpms
    card = self.tpms_card_rect(rect, show_tpms)
    x0, y0, w, h = card.x, card.y, card.width, card.height

    exp_active = False
    pressed = False
    try:
      exp_active = bool(hud._exp_button._held_or_actual_mode())
      pressed = bool(hud._exp_button.is_pressed)
    except Exception:
      pass

    # Read blindspot state for glowing arcs around the car
    left_bsd = False
    right_bsd = False
    try:
      cs = sm["carState"]
      left_bsd = bool(cs.leftBlindspot)
      right_bsd = bool(cs.rightBlindspot)
    except Exception:
      pass
    try:
      view = read_amapnavi(sm)
      if view is not None:
        left_bsd = left_bsd or bool(view.blind("left") & ~8)
        right_bsd = right_bsd or bool(view.blind("right") & ~8)
    except Exception:
      pass

    # Read 4-wheel TPMS
    fl = fr = rl_v = rr = 0.0
    if show_tpms > 0:
      try:
        tpms = sm["carState"].tpms
        fl, fr, rl_v, rr = float(tpms.fl), float(tpms.fr), float(tpms.rl), float(tpms.rr)
      except Exception:
        pass

    fl_txt, unit_txt, fl_col, fl_low = self._format_tpms(fl)
    fr_txt, _, fr_col, fr_low = self._format_tpms(fr)
    rl_txt, _, rl_col, rl_low = self._format_tpms(rl_v)
    rr_txt, _, rr_col, rr_low = self._format_tpms(rr)
    any_low = show_tpms > 0 and (fl_low or fr_low or rl_low or rr_low)

    # Card appearance reflects Experimental Mode + press state
    if exp_active:
      bg = rl.Color(34, 24, 12, 224 if pressed else 206)
      bd = GLASS_BORDER_EXP
      bd_w = 2.8
    elif ui_state.status == UIStatus.ENGAGED:
      bg = rl.Color(15, 24, 30, 224 if pressed else 198)
      bd = GLASS_BORDER_ACTIVE
      bd_w = 2.0
    else:
      bg = rl.Color(15, 21, 32, 224 if pressed else 198)
      bd = GLASS_BORDER
      bd_w = 1.8

    self._draw_box(x0, y0, w, h, bg, border=bd, radius=26.0, thickness=bd_w)

    # Top mini header inside car card: Experimental Mode indicator + status tag
    if exp_active:
      self._draw_chip("实验模式 EXP", x0 + 16.0, y0 + 12.0, 30.0, AMBER_BG, AMBER,
                      hud._font_display, font_size=18.0, border=AMBER, pad_x=10.0)
    else:
      lbl = "标准 · 点车切实验" if show_tpms > 0 else "标准模式"
      self._draw_text(lbl, x0 + 18.0, y0 + 27.0, 17.0, TEXT_DIM, hud._font_display, align="left_center")

    if any_low:
      self._draw_text("低压预警", x0 + w - 16.0, y0 + 27.0, 17.0, RED, hud._font_display, align="right_center")
    elif left_bsd or right_bsd:
      self._draw_text("侧后盲区", x0 + w - 16.0, y0 + 27.0, 17.0, AMBER, hud._font_display, align="right_center")

    # Center High-Precision Car Texture (neo_car_top.png)
    car_h = 204.0 if show_tpms > 0 else 160.0
    car_w = car_h * (220.0 / 380.0)
    car_x = x0 + (w - car_w) * 0.5
    car_y = y0 + 50.0 + (h - 62.0 - car_h) * 0.5

    # Subtle twin headlight beams when Experimental Mode is ON
    if exp_active:
      beam_y = car_y + 12.0
      rl.draw_circle(int(car_x + car_w * 0.30), int(beam_y), 14.0, rl.Color(251, 191, 36, 75))
      rl.draw_circle(int(car_x + car_w * 0.70), int(beam_y), 14.0, rl.Color(251, 191, 36, 75))
      rl.draw_circle(int(car_x + car_w * 0.30), int(beam_y), 6.0, rl.Color(254, 243, 199, 175))
      rl.draw_circle(int(car_x + car_w * 0.70), int(beam_y), 6.0, rl.Color(254, 243, 199, 175))

    car_tint = rl.Color(255, 224, 155, 255) if exp_active else (
      rl.Color(220, 255, 242, 255) if ui_state.status == UIStatus.ENGAGED else rl.WHITE
    )
    if self._car_tex is not None:
      hud._draw_texture_rect(self._car_tex, car_x, car_y, car_w, car_h, tint=car_tint)
    else:
      # Fallback clean vector silhouette if texture missing in unit tests
      self._draw_box(car_x + 18.0, car_y + 10.0, car_w - 36.0, car_h - 20.0,
                     rl.Color(45, 56, 72, 200), border=car_tint, radius=24.0, thickness=2.2)

    # Rear Blind-Spot Glowing Amber Arcs (exact signature detail from reference image)
    arc_cy = car_y + car_h * 0.68
    arc_r = car_w * 0.56
    if right_bsd:
      self._draw_bsd_glow_arc(car_x + car_w * 0.52, arc_cy, arc_r, -10.0, 78.0)
    if left_bsd:
      self._draw_bsd_glow_arc(car_x + car_w * 0.48, arc_cy, arc_r, 102.0, 190.0)

    # 4-Wheel TPMS Readouts Flanking the 4 Tires (generous room for rear BSD glow arc)
    if show_tpms > 0:
      left_x = car_x - 28.0
      right_x = car_x + car_w + 28.0
      front_y = car_y + car_h * 0.25
      rear_y = car_y + car_h * 0.74

      for tx, ty, val_txt, col, align in (
        (left_x, front_y, fl_txt, fl_col, "right_center"),
        (right_x, front_y, fr_txt, fr_col, "left_center"),
        (left_x, rear_y, rl_txt, rl_col, "right_center"),
        (right_x, rear_y, rr_txt, rr_col, "left_center"),
      ):
        self._draw_text(val_txt, tx, ty - 11.0, 34.0, col, hud._font_bold,
                        align=align, border_width=1.0, shadow_offset=2.0)
        self._draw_text(unit_txt, tx, ty + 17.0, 19.0, TEXT_DIM, hud._font_display,
                        align=align, border_width=0.5, shadow_offset=1.0)
