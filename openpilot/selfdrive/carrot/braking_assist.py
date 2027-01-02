#!/usr/bin/env python3
"""跟停 / 下坡制动辅助。

把三件互相配合的事集中在一个新文件里，尽量不改上游文件；外部只需要两个调用点
（每个 1~2 行，见文件末尾注释）：

  1. 静止/低速前车：comfort_brake × 0.8，期望跟车距离前移（cpv9 既有行为）
     - 期望距离 = v^2/(2·comfort_brake) + t_follow·v + stop_distance
     - 15.7 m/s 时 76 m -> 89 m，相当于提前约 0.8 s 开始制动
  2. 跟车/停车场景放宽规划减速度下限：-2.0 -> -3.0
     - 平路跟停需要约 1.8 m/s^2，-2.0 只是刚好够；下坡还要再吃掉 0.5~1.0
     - 只放宽"允许范围"，不影响无前车时的巡航手感
  3. 坡度前馈补偿：用 aEgo 与下发命令的稳态差值估计 g·sin(theta)，加回请求
     - 车端把加速度请求按平地标定执行，下坡时 a_actual ≈ a_req + g·sin(theta)
     - 实测事故日志里长期存在 +0.89 m/s^2 的差值（约 5% 坡）
     - 估计量必须和"实际下发的命令"比较，否则补偿会自我抵消

调参：Web 页面「参数设置 → 制动辅助(下坡)」实时生效（amapnavi/nav_params.html），
本模块每秒重读一次 amapnavi/nav_params.json：
  BrakingAssistEnable  0/1               默认 1，整体开关（0 = 完全回到原车纵向）
  GradeCompEnable      0/1               默认 1，只关坡度补偿
  GradeCompMax         百分之一 m/s^2    默认 150 (1.5)，估计量限幅
文件缺失或值非法时回落到本文件顶部的常量。

调试：每 0.5 秒把内部状态写到 /dev/shm/braking_assist.json，车上看：
  cat /dev/shm/braking_assist.json
"""
from __future__ import annotations

from collections import deque
import json
import math
from pathlib import Path

from openpilot.common.params import Params
from openpilot.common.realtime import DT_CTRL

DEBUG_PATH = Path('/dev/shm/braking_assist.json')
# Web「参数设置 → 制动辅助(下坡)」写的就是这个文件（amapnavi/UnifiedParams）。
NAV_PARAMS_PATH = Path(__file__).resolve().parent / 'amapnavi' / 'nav_params.json'

# --- 跟车减速度下限 ---
A_CRUISE_MIN = -2.0          # 与 longitudinal_planner 里的同名常量保持一致
A_CRUISE_MIN_FOLLOW = -3.0   # 有近距/慢速前车时允许的更深制动
FOLLOW_LEAD_GAP_S = 6.0      # 前车在 v_ego*6 秒的距离内开始放宽
FOLLOW_LEAD_GAP_MIN = 120.0  # 但至少 120 米
FOLLOW_LEAD_GAP_FADE = 2.0   # 到 2 倍的"近距"之外完全回到 -2.0，线性过渡
MIN_ACCEL_SLEW = 1.0         # m/s^2/s，下限本身的变化速率限制，避免阶跃

# --- 静止/低速前车 ---
# 收紧静止/低速前车舒适制动系数（0.80 -> 0.65），让跟停提前约 1.3~1.9s 平顺介入、降低峰值减速度；
# 并对慢车权重做“快介入/慢释放”滤波，避免远距视觉<->雷达抖动导致犹豫点刹。
SLOW_LEAD_V = 5.5            # m/s，约 20 km/h，低于它完全生效
SLOW_LEAD_V_FADE = 8.5       # m/s，约 30.6 km/h，高于它完全不生效，中间线性过渡
SLOW_LEAD_COMFORT_FACTOR = 0.65
SLOW_WEIGHT_TAU_ATTACK = 0.15   # 秒，发现静止/低速前车迅速建立信心
SLOW_WEIGHT_TAU_RELEASE = 1.50  # 秒，远距视觉/雷达跳变时保持稳定不松脚

# --- 下坡制动补偿（严格仅下坡制动，禁止负值放大加速） ---
GRADE_TAU_ATTACK = 2.5       # 进入下坡时的平滑跟随时间常数，秒（防制动迟滞过冲）
GRADE_TAU_RELEASE = 2.0      # 退出下坡/恢复平路时的释放时间常数，秒
GRADE_MAX = 0.80             # 估计量限幅，m/s^2（严格 >= 0，绝不为负）
GRADE_MIN_SPEED = 3.0        # 低于这个车速不更新估计（含停车抖动）
GRADE_DECAY_TAU = 1.5        # 非制动/条件不满足时估计值回零的时间常数，秒
GRADE_ACTUATOR_LAG_STEPS = 40   # 0.40s @ 100Hz，抵消车端液压制动响应延迟，消除点刹正反馈
GRADE_DEADBAND = 0.25        # m/s^2，平路误差死区，避免平路制动被误判为下坡
GRADE_MAX_CMD_RATE = 0.35    # m/s^3，仅在稳态制动段更新坡度，制动初段斜坡冻结
GRADE_COMP_SLEW = 0.40       # m/s^2/s，补偿量输出速率上限，杜绝突兀点刹


class BrakingAssist:
  def __init__(self):
    self.params = Params()
    self._count = 0
    self._load_params()

    self.grade = 0.0        # 估计的下坡重力加速度分量，m/s^2，严格 >= 0
    self._comp_applied = 0.0
    self._sent_buf: deque[float] = deque(maxlen=GRADE_ACTUATOR_LAG_STEPS + 1)
    self._prev_cmd: float | None = None
    self._slow_weight_filt = 0.0
    self.min_bound = A_CRUISE_MIN  # 当前生效的规划减速度下限（带速率限制）
    self.last_debug: dict[str, float] = {}

  def _load_params(self) -> None:
    # 这三个键不在 params_pyx 的白名单里，写系统参数会被拒，所以 Web 页面
    # （amapnavi/nav_params.json）是唯一生效的入口；文件缺失、字段类型不对时
    # 回落到本文件顶部的常量，保证任何情况下行为都是确定的。
    data = self._read_nav_params()
    self.enable = self._pick_bool(data, "BrakingAssistEnable", True)
    self.enable_grade = self._pick_bool(data, "GradeCompEnable", True)
    hundredths = self._pick_number(data, "GradeCompMax")
    self.max_grade = (hundredths * 0.01 if hundredths is not None and 10 <= hundredths <= 300
                      else GRADE_MAX)

  def _read_nav_params(self) -> dict:
    try:
      with NAV_PARAMS_PATH.open('r', encoding='utf-8') as f:
        data = json.load(f)
      return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
      return {}

  def _pick_bool(self, data: dict, name: str, default: bool) -> bool:
    if name in data:
      raw = data[name]
      if isinstance(raw, bool):
        return raw
      try:
        return bool(int(raw))
      except (TypeError, ValueError):
        pass
    return self._bool_param(name, default)

  def _pick_number(self, data: dict, name: str):
    if name in data:
      try:
        return float(data[name])
      except (TypeError, ValueError):
        pass
    try:
      return self.params.get_float(name)
    except Exception:
      return None

  def _bool_param(self, name: str, default: bool) -> bool:
    try:
      raw = self.params.get(name)
    except Exception:
      return default
    if raw in (None, b''):
      return default
    return raw not in (b'0', b'false', b'False')

  # ------------------------------------------------------------------ 前车相关
  def _slow_weight(self, v_lead: float) -> float:
    """前车越慢权重越大：<=5 m/s 为 1，>=7 m/s 为 0，中间线性过渡。"""
    span = max(SLOW_LEAD_V_FADE - SLOW_LEAD_V, 1e-6)
    return float(min(max((SLOW_LEAD_V_FADE - v_lead) / span, 0.0), 1.0))

  def _gap_weight(self, d_rel: float, v_ego: float) -> float:
    """前车越近权重越大：近距为 1，两倍近距之外为 0。"""
    gap_full = max(FOLLOW_LEAD_GAP_MIN, v_ego * FOLLOW_LEAD_GAP_S)
    gap_zero = gap_full * FOLLOW_LEAD_GAP_FADE
    return float(min(max((gap_zero - d_rel) / max(gap_zero - gap_full, 1e-6), 0.0), 1.0))

  def _lead_weight(self, radar_state, v_ego: float) -> float:
    if not self.enable:
      return 0.0
    lead = radar_state.leadOne
    if not lead.status:
      return 0.0
    return max(self._slow_weight(lead.vLead), self._gap_weight(lead.dRel, v_ego))

  def comfort_brake_factor(self, radar_state, dt: float = 0.05) -> float:
    """静止/低速前车时收紧舒适制动，让期望跟车距离前移（快介入、慢释放，消除犹豫点刹）。"""
    if not self.enable:
      self._slow_weight_filt = 0.0
      return 1.0
    lead = radar_state.leadOne
    if not lead.status:
      raw_w = 0.0
    else:
      raw_w = self._slow_weight(lead.vLead)
    tau = SLOW_WEIGHT_TAU_ATTACK if raw_w > self._slow_weight_filt else SLOW_WEIGHT_TAU_RELEASE
    alpha = 1.0 - math.exp(-max(dt, 1e-3) / tau)
    self._slow_weight_filt += alpha * (raw_w - self._slow_weight_filt)
    return 1.0 - self._slow_weight_filt * (1.0 - SLOW_LEAD_COMFORT_FACTOR)

  def min_accel(self, radar_state, v_ego: float, dt: float = 0.05) -> float:
    """规划减速度下限：前车越近/越慢越深，并按速率限制平滑过去。

    这里只放宽"允许范围"，不直接下发制动，所以斜坡本身不会造成顿挫；
    加速率限制是为了避免 MPC 可行域突变时让 aTarget 跳一下。
    """
    self._count += 1
    if self._count % 20 == 0:
      self._load_params()
    target = A_CRUISE_MIN + self._lead_weight(radar_state, v_ego) * (A_CRUISE_MIN_FOLLOW - A_CRUISE_MIN)
    step = MIN_ACCEL_SLEW * max(dt, 1e-3)
    self.min_bound += min(max(target - self.min_bound, -step), step)
    return self.min_bound

  # ------------------------------------------------------------------ 坡度补偿
  def _update_grade(self, accel_cmd: float, v_ego: float, a_ego: float, gas_pressed: bool,
                    brake_pressed: bool, long_active: bool) -> None:
    cmd_rate = (abs(accel_cmd - self._prev_cmd) / DT_CTRL) if self._prev_cmd is not None else 0.0
    self._prev_cmd = accel_cmd

    if not long_active or gas_pressed or brake_pressed or v_ego <= GRADE_MIN_SPEED:
      self._sent_buf.clear()
      self.grade -= self.grade * (1.0 - math.exp(-DT_CTRL / GRADE_DECAY_TAU))
      self.grade = max(0.0, self.grade)
      return

    # 严格只在稳态制动区间（accel_cmd < -0.15 且命令变化平缓）估计下坡重力：
    # 1) 杜绝加速段涡轮/变速箱迟滞引发负 grade 正反馈急加速；
    # 2) 用 0.40s 延迟的历史下发值对齐液压制动延迟，杜绝平路点刹过冲。
    lagged_sent = self._sent_buf[0] if len(self._sent_buf) > GRADE_ACTUATOR_LAG_STEPS else None
    steady_braking = (
      self.enable and self.enable_grade
      and lagged_sent is not None
      and accel_cmd < -0.15 and lagged_sent < -0.15
      and cmd_rate <= GRADE_MAX_CMD_RATE
      and math.isfinite(a_ego) and math.isfinite(lagged_sent)
    )
    if steady_braking:
      raw_err = a_ego - lagged_sent
      # 严格下坡单向 + 平路死区：仅当实测减速度明显弱于预期时才计入正坡度
      grade_meas = max(0.0, min(self.max_grade, raw_err - GRADE_DEADBAND))
      tau = GRADE_TAU_ATTACK if grade_meas > self.grade else GRADE_TAU_RELEASE
      alpha = 1.0 - math.exp(-DT_CTRL / tau)
      self.grade += alpha * (grade_meas - self.grade)
    elif accel_cmd >= -0.05:
      # 退出制动时较快回零，防止残余补偿带入下次轻刹
      self.grade -= self.grade * (1.0 - math.exp(-DT_CTRL / GRADE_DECAY_TAU))
    self.grade = max(0.0, min(self.max_grade, self.grade))

  def apply(self, accel: float, cs, long_active: bool, limit_min: float, limit_max: float = float('inf')) -> float:
    """在下发 actuators.accel 之前调用：仅在下坡制动时平滑叠加下坡补偿，绝不放大正加速度。"""
    self._count += 1
    if self._count % 100 == 0:
      self._load_params()

    if accel is None or not math.isfinite(accel):
      return accel

    accel_f = float(accel)
    self._update_grade(accel_f, cs.vEgo, cs.aEgo, cs.gasPressed, cs.brakePressed, long_active)

    # 仅在主动制动（accel < -0.05）且开启下坡补偿时施加正补偿，带速率限制杜绝顿挫
    if self.enable and self.enable_grade and long_active and accel_f < -0.05:
      # 轻刹区间（-0.05 ~ -0.35）按比例平滑淡入，避免过零点台阶
      fade = min(1.0, (-accel_f - 0.05) / 0.30)
      target_comp = max(0.0, self.grade) * fade
    else:
      target_comp = 0.0

    step = GRADE_COMP_SLEW * DT_CTRL
    self._comp_applied += min(max(target_comp - self._comp_applied, -step), step)
    self._comp_applied = max(0.0, self._comp_applied)

    out = accel_f - self._comp_applied
    if math.isfinite(limit_min):
      out = max(limit_min, out)      # 不请求超出执行层能力的加速度
    if math.isfinite(limit_max):
      out = min(limit_max, out)
    if long_active and not cs.gasPressed and not cs.brakePressed:
      self._sent_buf.append(out)

    if self._count % 50 == 0:
      self._publish(accel_f, out, cs)
    return out

  def _publish(self, accel: float, out: float, cs) -> None:
    self.last_debug = {
      'grade': round(self.grade, 3),
      'min_bound': round(self.min_bound, 3),
      'cmd_in': round(accel, 3),
      'cmd_out': round(out, 3),
      'aEgo': round(float(cs.aEgo), 3) if math.isfinite(cs.aEgo) else 0.0,
      'vEgo': round(float(cs.vEgo), 2),
      'enable': int(self.enable),
      'grade_enable': int(self.enable_grade),
    }
    try:
      DEBUG_PATH.write_text(json.dumps(self.last_debug), encoding='utf-8')
    except OSError:
      pass
