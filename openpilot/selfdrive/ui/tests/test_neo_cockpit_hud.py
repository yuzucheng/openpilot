"""Unit tests for Style A Neo-Cockpit HUD (zero-omission, swapped nav/TPMS, fused Exp car)."""
from __future__ import annotations

import importlib.util
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace


REPO_ROOT = Path(__file__).parents[3]
NEO_PATH = Path(__file__).parents[1] / "onroad" / "neo_cockpit_hud.py"
DM_PATH = Path(__file__).parents[1] / "dm_preview.py"


def _load_neo_env(monkeypatch):
  @dataclass(frozen=True)
  class Color:
    r: int
    g: int
    b: int
    a: int

  @dataclass
  class Rectangle:
    x: float
    y: float
    width: float
    height: float

  @dataclass
  class Vector2:
    x: float
    y: float

  draws = {"texts": [], "boxes": [], "rings": [], "bsd": [], "textures": []}

  raylib = types.ModuleType("pyray")
  raylib.Color = Color
  raylib.Rectangle = Rectangle
  raylib.Vector2 = Vector2
  raylib.WHITE = Color(255, 255, 255, 255)
  raylib.BLACK = Color(0, 0, 0, 255)
  raylib.BLANK = Color(0, 0, 0, 0)
  raylib.GREEN = Color(0, 255, 0, 255)
  raylib.YELLOW = Color(255, 255, 0, 255)
  raylib.draw_rectangle_gradient_v = lambda *a, **k: None
  raylib.draw_rectangle = lambda *a, **k: None
  raylib.draw_circle = lambda *a, **k: None
  raylib.draw_circle_lines = lambda *a, **k: None
  raylib.draw_line_ex = lambda *a, **k: None
  raylib.draw_triangle = lambda *a, **k: None
  raylib.draw_ring = lambda center, r1, r2, s, e, seg, col: draws["rings"].append((center.x, center.y, s, e, col))
  raylib.draw_rectangle_rounded = lambda r, *a: draws["boxes"].append((r.x, r.y, r.width, r.height))
  raylib.draw_rectangle_rounded_lines_ex = lambda *a, **k: None
  raylib.draw_texture_pro = lambda *a, **k: draws["textures"].append(a)

  car_state = SimpleNamespace(
    aEgo=0.6,
    leftBlindspot=False,
    rightBlindspot=True,
    leftBlinker=True,
    rightBlinker=False,
    tpms=SimpleNamespace(fl=35.0, fr=35.0, rl=36.0, rr=29.0),
    gearShifter="drive",
    gearStep=0,
  )
  carrot_man = SimpleNamespace(
    xSpdLimit=80,
    xSpdDist=320,
    xSignType=1,
    nRoadLimitSpeed=80,
    activeCarrot=2,
    navPathVertexCount=12,
    trafficState=2,
    trafficStateCarrot=0,
    xTurnInfo=2,
    xDistToTurn=240,
    nGoPosDist=12400,
    nGoPosTime=1080,
    atcType="prepare right",
    sdiDescr="交通监控",
    szSdiDescr="交通监控",
    szPosRoadName="深南大道",
    szTBTMainText="深南大道右转",
    desiredSpeed=65.0,
    desiredSource="vturn",
    vehicleNaviCurveCurrentSpeed=0.0,
    vehicleNaviCurveIsRamp=False,
    vehicleNaviJunctionType=0,
    vehicleNaviJunctionSide=0,
    vehicleNaviJunctionDistance=0.0,
  )
  sm = {
    "carState": car_state,
    "carrotMan": carrot_man,
    "radarState": SimpleNamespace(leadOne=SimpleNamespace(status=True, dRel=32.4, vRel=-0.6, vLead=17.8)),
    "longitudinalPlan": SimpleNamespace(myDrivingMode=3, cruiseTarget=0.0),
    "controlsState": SimpleNamespace(lateralControlState=SimpleNamespace(torqueState=SimpleNamespace(output=0.38))),
    "gpsLocationExternal": SimpleNamespace(hasFix=True),
    "gpsLocation": SimpleNamespace(hasFix=False),
  }

  fake_ui_state = SimpleNamespace(
    sm=sm,
    status=1,
    is_metric=True,
    usbgpu_present=True,
    usbgpu_compiled=True,
    usbgpu_compile_pending=False,
    usbgpu_loading=False,
    usbgpu_active=True,
    usbgpu_startup_failed=False,
  )

  fake_amap_view = SimpleNamespace(
    ext_blinker=0,
    left_device=1,
    right_device=1,
    has_distance=True,
    distances={"lf": (1, 8.2), "lb": (1, 3.6), "rf": (1, 6.5), "rb": (1, 2.8)},
    blind=lambda side: (8 | 32 | 1) if side == "right" else 0,
    device=lambda side: 1,
  )
  stubs = {
    "pyray": raylib,
    "openpilot.selfdrive.carrot.deceleration_source": SimpleNamespace(format_vehicle_navi_junction=lambda *a: ""),
    "openpilot.selfdrive.modeld.egpu_telemetry": SimpleNamespace(
      read_egpu_telemetry=lambda: {"active": True},
      format_hud_telemetry=lambda tel: ("eGPU RX9060XT", "20Hz · 38ms · 52°C", "ok"),
    ),
    "openpilot.selfdrive.ui.amapnavi_overlay": SimpleNamespace(
      BLIND_FRONT=16, BLIND_REAR=32, BLIND_SOLID_LINE=8, BLINKER_LEFT=1, BLINKER_RIGHT=2,
      DEVICE_LIDAR=1, SHOOT_FLAG="/tmp/nonexistent_shoot_flag",
      _front_blind=lambda sm: {"left": False, "right": False},
      _radar_side_leads=lambda sm: {"left": (False, 0.0), "right": (False, 0.0)},
      _stock_blindspots=lambda sm: {"left": False, "right": True},
      icon_color=lambda b: Color(239, 68, 68, 255),
      ext_state_from=lambda sm: 1,
      read_amapnavi=lambda sm: fake_amap_view,
    ),
    "openpilot.selfdrive.ui.big_model_badge": SimpleNamespace(draw=lambda *a: None),
    "openpilot.selfdrive.ui.carrot_gps_badge": SimpleNamespace(phone_gps_active=lambda: False),
    "openpilot.selfdrive.ui.signal_status": SimpleNamespace(
      signal_detection_paused=lambda sm: False,
      draw_signal_pause=lambda *a: None,
      draw_signal_assist=lambda *a: None,
    ),
    "openpilot.selfdrive.ui.ui_state": SimpleNamespace(
      ui_state=fake_ui_state,
      UIStatus=SimpleNamespace(ENGAGED=1, DISENGAGED=2, OVERRIDE=3),
    ),
    "openpilot.system.hardware.usbgpu": SimpleNamespace(
      usbgpu_badge_state=lambda *a: "active",
    ),
    "openpilot.system.ui.lib.application": SimpleNamespace(
      gui_app=SimpleNamespace(texture=lambda path: SimpleNamespace(path=path, width=220, height=380)),
      FontWeight=SimpleNamespace(DISPLAY=4),
    ),
    "openpilot.system.ui.lib.multilang": SimpleNamespace(tr=lambda s: s),
    "openpilot.system.ui.lib.text_measure": SimpleNamespace(
      measure_text_cached=lambda font, text, size: Vector2(len(text) * size * 0.55, size),
    ),
    "openpilot.system.ui.lib.text_draw": SimpleNamespace(
      draw_text_ui_style=lambda text, x, y, size, color, **kw: draws["texts"].append((text, x, y, size, color)),
    ),
  }
  for name, mod in stubs.items():
    monkeypatch.setitem(sys.modules, name, mod)

  spec = importlib.util.spec_from_file_location("_test_neo_cockpit_hud", NEO_PATH)
  mod = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(mod)
  return mod, raylib, draws, fake_ui_state


def test_neo_hud_renders_all_elements_and_swapped_positions(monkeypatch):
  monkeypatch.setenv("BRANCH_HUD_STYLE", "neo_a")
  mod, rl, draws, _ = _load_neo_env(monkeypatch)

  neo = mod.NeoCockpitHud()
  rect = rl.Rectangle(30, 30, 2100, 1020)

  fake_hud = SimpleNamespace(
    is_cruise_available=True,
    is_cruise_set=True,
    _engaged=True,
    speed=68.0,
    set_speed=80.0,
    _debug_speed_panel=False,
    _blink_timer=4,
    _show_device_state=1,
    _show_date_time=1,
    _show_tpms=1,
    _longitudinal_personality=1,
    _date_time_text="14:28",
    _date_text="01-02(Sat)",
    _cpu_temp=64.0,
    _memory_usage=74,
    _voltage=14.1,
    _cpu_temp_text="64°C",
    _memory_usage_text="74%",
    _disk_usage_text="42%",
    _voltage_text="14.1V",
    _font_bold="bold",
    _font_semi_bold="semi",
    _font_display="disp",
    _traffic_red_icon="red",
    _traffic_green_icon="green",
    _exp_button=SimpleNamespace(_held_or_actual_mode=lambda: True, is_pressed=False),
    _plot_renderer=SimpleNamespace(paint=lambda *a: None),
    _set_speed_override=SimpleNamespace(
      compute=lambda sm, s: SimpleNamespace(active=True, speed_kph=65.0, label="vturn", speed_color_mode=2)
    ),
    _get_speed_limit_info=lambda: (80, 1, 80),
    _get_gear_text=lambda: "D",
    _get_cruise_gap=lambda: 2,
    _get_driving_mode_text_and_color=lambda: ("norm", rl.Color(96, 165, 250, 255)),
    _gps_has_fix=lambda: True,
    _get_active_carrot=lambda: 2,
    _get_nav_path_vertex_count=lambda: 12,
    _get_traffic_state=lambda: 2,
    _get_traffic_state_carrot=lambda: 0,
    _refresh_date_time_text=lambda *a: None,
    _get_turn_info_hud_data=lambda: {
      "active_carrot": 2,
      "x_turn_info": 2,
      "x_dist_to_turn": 240,
      "n_go_pos_dist": 12400,
      "n_go_pos_time": 1080,
      "atc_type": "prepare right",
      "sdi_descr": "交通监控",
      "road_name": "深南大道",
      "tbt_main_text": "深南大道右转",
    },
    _get_lane_info_hud_data=lambda: {
      "count": 4,
      "turn_info": [2, 1, 1, 4],
      "available": [0, 1, 1, 4],
      "etc_info": [0, 0, 0x80, 0x80],
    },
    _draw_turn_icon=lambda *a: None,
    _draw_lane_arrow=lambda *a: None,
    _draw_texture_rect=lambda *a, **k: draws["textures"].append((a, k)),
    _format_turn_distance_text=lambda d: f"{d} m",
    _format_eta_text=lambda s: "Arrive: 18.0min(14:46)",
    _format_go_pos_distance_text=lambda d: "12.4km",
  )

  neo.paint(fake_hud, rect)

  rendered_texts = {t[0]: (t[1], t[2]) for t in draws["texts"]}

  # Verify core original elements are ALL present
  for expected in ("68", "80", "测速 CAM", "320 m", "D", "norm", "GPS", "N", "E1", "RTE",
                   "14:28", "01-02(Sat)", "eGPU RX9060XT", "64°C", "74%", "42%", "14.1V",
                   "深南大道右转", "240 m", "交通监控", "推荐 -/4 道", "红绿灯", "实验模式 EXP", "2.4", "2.0",
                   "左前 8.2m", "左后 3.6m", "右前 6.5m", "右后 2.8m"):
    assert expected in rendered_texts, f"Missing expected HUD text: {expected} (got {list(rendered_texts)})"

  # Verify unified Navigation + Lane arrows + Traffic Light live in TOP-LEFT (x < 900, y < 380)
  assert rendered_texts["深南大道右转"][0] < 900
  assert rendered_texts["深南大道右转"][1] < 200
  assert rendered_texts["推荐 -/4 道"][0] < 900
  assert rendered_texts["推荐 -/4 道"][1] < 320
  assert rendered_texts["红绿灯"][0] < 900
  assert rendered_texts["红绿灯"][1] < 380

  # Verify Core Driving Island lives in BOTTOM-LEFT (x < 600, y > 650)
  assert rendered_texts["68"][0] < 600
  assert rendered_texts["68"][1] > 650

  # Verify TPMS + Experimental Mode Car lives in BOTTOM-RIGHT (x > 1600, y > 650)
  tpms_rect = neo.tpms_card_rect(rect, 1)
  assert tpms_rect.x > 1600 and tpms_rect.y > 700
  assert rendered_texts["实验模式 EXP"][0] > 1600
  assert rendered_texts["实验模式 EXP"][1] > 700

  # Verify Top-Center is a SINGLE ROW (y < 110) carrying BOTH NOA/ATC status and 4-corner BSD distances
  assert rendered_texts["左前 8.2m"][1] < 110
  assert rendered_texts["右后 2.8m"][1] < 110
  assert "四角盲区 / BSD" not in rendered_texts

  # Verify right blindspot amber glow arc was drawn
  assert len(draws["rings"]) >= 3

  # Verify cache_key runs cleanly and returns hashable tuple
  k = neo.cache_key(fake_hud)
  assert isinstance(k, tuple) and hash(k) is not None


def test_branch_hud_style_switch(monkeypatch):
  monkeypatch.setenv("BRANCH_HUD_STYLE", "classic")
  mod, rl, _, _ = _load_neo_env(monkeypatch)
  assert not mod.NeoCockpitHud.is_enabled(rl.Rectangle(0, 0, 2100, 1020))

  monkeypatch.setenv("BRANCH_HUD_STYLE", "neo_a")
  assert mod.NeoCockpitHud.is_enabled(rl.Rectangle(0, 0, 2100, 1020))
  # Narrow/mici displays stay untouched
  assert not mod.NeoCockpitHud.is_enabled(rl.Rectangle(0, 0, 1000, 600))
