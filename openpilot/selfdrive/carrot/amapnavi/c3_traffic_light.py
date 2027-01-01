#!/usr/bin/env python3
"""C3 自适应红绿灯多箭头 + 物理读秒 OCR 服务 (MNN OpenCL FP16).

设计原则：
  - 独立离线运行：不开导航、不开 App 也能靠车速/档位自适应变频工作；
  - 硬件自适应：检测到 UsbGpuActive==1（外置显卡已接管 modeld，Adreno 630 空闲）
    且 SoC 温度 < 80°C 时启用两级 Autoware MNN-FP16 推理：
      1) tlr_yolox_s.mnn (416x416, ~65ms): 精准检测车辆信号灯并过滤行人灯；
      2) tl_cls_mbv2.mnn (224x224, ~9.7ms): 11 类多箭头+灯色分类；
      3) 7-Segment LED 两位数字识别 + 连续 -1s 时序校验锁 (< 2ms)：防误报读秒。
  - 无外置显卡 C3：绝不抢占 Adreno 630（保留给 modeld），由手机端 AmapNavi SR 增强。
  - 结果原子写入 /dev/shm/c3_traffic_light.json，供 C3 与 AmapNavi SR (:8888/traffic_light.json) 共用。
"""

from __future__ import annotations

import ctypes
import glob
import json
import math
import os
import threading
import time
from collections import deque

import cv2
import numpy as np

SHM_TL_STATE = "/dev/shm/c3_traffic_light.json"
SHM_TL_TMP = "/dev/shm/c3_traffic_light.json.tmp"
USB_GPU_PARAM = "/data/params/d/UsbGpuActive"

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_BIN_DIR = os.path.join(_BASE_DIR, "vision_bin")
_LIB_PATH = os.path.join(_BIN_DIR, "libc3_vision.so")
_DET_MODEL = os.path.join(_BIN_DIR, "tlr_yolox_s.mnn")
_DET_CACHE = os.path.join(_BIN_DIR, "tlr_yolox_s.clcache")
_CLS_MODEL = os.path.join(_BIN_DIR, "tl_cls_mbv2.mnn")
_CLS_CACHE = os.path.join(_BIN_DIR, "tl_cls_mbv2.clcache")

SLOT_DET = 1
SLOT_CLS = 2

DET_SIZE = 416
DET_ANCHORS = 3549
DET_COLS = 8
CLS_SIZE = 224
CLS_CLASSES = 11

CLS_LABELS = (
  "green",
  "left,red",
  "left,red,straight",
  "red",
  "red,right",
  "red,straight",
  "unknown",
  "yellow",
  "red,up_left",
  "red,right,straight",
  "red,up_right",
)

_IMAGENET_MEAN = np.array([123.675, 116.28, 103.53], dtype=np.float32)
_IMAGENET_STD = np.array([58.395, 57.12, 57.375], dtype=np.float32)

# Precomputed YOLOX 416x416 grids & strides (52x52 s=8, 26x26 s=16, 13x13 s=32)
_gx_list, _gy_list, _st_list = [], [], []
for _s in (8, 16, 32):
  _g = DET_SIZE // _s
  _yv, _xv = np.meshgrid(np.arange(_g), np.arange(_g), indexing="ij")
  _gx_list.append(_xv.reshape(-1))
  _gy_list.append(_yv.reshape(-1))
  _st_list.append(np.full(_g * _g, _s, dtype=np.float32))
_GX = np.concatenate(_gx_list).astype(np.float32)
_GY = np.concatenate(_gy_list).astype(np.float32)
_ST = np.concatenate(_st_list).astype(np.float32)

# 7-segment bitmask: (a=top, b=tr, c=br, d=bot, e=bl, f=tl, g=mid)
_SEG7_MAP = {
  0b1111110: 0,
  0b0110000: 1,
  0b1101101: 2,
  0b1111001: 3,
  0b0110011: 4,
  0b1011011: 5,
  0b1011111: 6,
  0b0011111: 6,
  0b1110000: 7,
  0b1110010: 7,
  0b1111111: 8,
  0b1111011: 9,
  0b1110011: 9,
}

TEMP_PAUSE_C = 80.0
TEMP_RESUME_C = 76.0
HIGHWAY_SLEEP_MPS = 21.0  # > 75.6 km/h


_SOC_THERM_PATHS = None


def _read_max_soc_temp_c() -> float:
  """读取真实 CPU/GPU SoC 温度，过滤 lmh-dcvs 等恒定 75°C 虚拟限频阈值区。"""
  global _SOC_THERM_PATHS
  if _SOC_THERM_PATHS is None:
    paths = []
    for z in glob.glob("/sys/class/thermal/thermal_zone*"):
      try:
        with open(os.path.join(z, "type"), "r") as f:
          ztype = f.read().strip().lower()
        if (ztype.startswith("cpu") or ztype.startswith("gpu")) and "step" not in ztype and "lowf" not in ztype:
          tp = os.path.join(z, "temp")
          if os.path.exists(tp):
            paths.append(tp)
      except Exception:
        pass
    _SOC_THERM_PATHS = paths or glob.glob("/sys/class/thermal/thermal_zone*/temp")
  max_c = 0.0
  for p in _SOC_THERM_PATHS:
    try:
      with open(p, "r") as f:
        v = int(f.read().strip())
      if v > 1000:
        v = v / 1000.0
      if 10.0 < v < 120.0 and v > max_c:
        max_c = float(v)
    except Exception:
      pass
  return max_c


def _is_egpu_active() -> bool:
  try:
    with open(USB_GPU_PARAM, "rb") as f:
      return f.read().strip() == b"1"
  except Exception:
    return False


def _decode_yolox(out_flat: np.ndarray, score_thr: float = 0.38, max_dets: int = 4) -> list[dict]:
  """Decode YOLOX-s [3549, 8] output keeping only vehicular traffic lights (cls=1)."""
  preds = out_flat.reshape(DET_ANCHORS, DET_COLS)
  # col 4 = obj, col 5 = bg, col 6 = vehicular traffic_light, col 7 = pedestrian
  car_scores = preds[:, 4] * preds[:, 6]
  ped_scores = preds[:, 4] * preds[:, 7]
  mask = (car_scores >= score_thr) & (car_scores >= ped_scores * 1.15)
  idxs = np.flatnonzero(mask)
  if idxs.size == 0:
    return []

  cx = (preds[idxs, 0] + _GX[idxs]) * _ST[idxs]
  cy = (preds[idxs, 1] + _GY[idxs]) * _ST[idxs]
  bw = np.exp(np.clip(preds[idxs, 2], -5.0, 5.0)) * _ST[idxs]
  bh = np.exp(np.clip(preds[idxs, 3], -5.0, 5.0)) * _ST[idxs]
  x1 = np.clip(cx - bw * 0.5, 0.0, DET_SIZE - 1.0)
  y1 = np.clip(cy - bh * 0.5, 0.0, DET_SIZE - 1.0)
  x2 = np.clip(cx + bw * 0.5, 0.0, DET_SIZE - 1.0)
  y2 = np.clip(cy + bh * 0.5, 0.0, DET_SIZE - 1.0)
  sc = car_scores[idxs]

  order = np.argsort(-sc)
  kept = []
  for oi in order:
    w_i = x2[oi] - x1[oi]
    h_i = y2[oi] - y1[oi]
    if w_i < 6.0 or h_i < 6.0:
      continue
    overlap = False
    for prev in kept:
      ix1 = max(float(x1[oi]), prev["x1"])
      iy1 = max(float(y1[oi]), prev["y1"])
      ix2 = min(float(x2[oi]), prev["x2"])
      iy2 = min(float(y2[oi]), prev["y2"])
      inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
      union = w_i * h_i + prev["w"] * prev["h"] - inter
      if union > 0.0 and inter / union > 0.45:
        overlap = True
        break
    if not overlap:
      kept.append({
        "x1": float(x1[oi]), "y1": float(y1[oi]),
        "x2": float(x2[oi]), "y2": float(y2[oi]),
        "cx": float(cx[oi]), "cy": float(cy[oi]),
        "w": float(w_i), "h": float(h_i),
        "score": float(sc[oi]),
      })
      if len(kept) >= max_dets:
        break
  return kept


def _classify_7seg_digit(binary_patch: np.ndarray) -> int | None:
  """Recognize a single illuminated 7-segment LED digit (0..9) from a tight binary mask."""
  h, w = binary_patch.shape[:2]
  if h < 10 or w < 3:
    return None
  # Very narrow vertical bar -> digit 1
  if w / float(h) < 0.34:
    fill = float(np.count_nonzero(binary_patch)) / float(h * w)
    return 1 if fill >= 0.42 else None
  if w / float(h) > 0.92:
    return None

  def _frac(y0, y1, x0, x1):
    ry0, ry1 = max(0, int(h * y0)), min(h, max(int(h * y0) + 1, int(h * y1)))
    rx0, rx1 = max(0, int(w * x0)), min(w, max(int(w * x0) + 1, int(w * x1)))
    sub = binary_patch[ry0:ry1, rx0:rx1]
    return float(np.count_nonzero(sub)) / float(max(1, sub.size))

  thr = 0.32
  a = 1 if _frac(0.00, 0.22, 0.22, 0.78) >= thr else 0
  b = 1 if _frac(0.14, 0.48, 0.65, 1.00) >= thr else 0
  c = 1 if _frac(0.52, 0.86, 0.65, 1.00) >= thr else 0
  d = 1 if _frac(0.78, 1.00, 0.22, 0.78) >= thr else 0
  e = 1 if _frac(0.52, 0.86, 0.00, 0.35) >= thr else 0
  f = 1 if _frac(0.14, 0.48, 0.00, 0.35) >= thr else 0
  g = 1 if _frac(0.40, 0.60, 0.22, 0.78) >= thr else 0
  bits = (a << 6) | (b << 5) | (c << 4) | (d << 3) | (e << 2) | (f << 1) | g
  return _SEG7_MAP.get(bits)


def detect_led_countdown(bgr_roi: np.ndarray, color_hint: str) -> int | None:
  """Extract a 1- or 2-digit LED countdown (1..99) inside/adjacent to a traffic-light housing."""
  if bgr_roi is None or bgr_roi.size == 0:
    return None
  rh, rw = bgr_roi.shape[:2]
  if rh < 14 or rw < 14:
    return None
  hsv = cv2.cvtColor(bgr_roi, cv2.COLOR_BGR2HSV)
  if color_hint == "red":
    m1 = cv2.inRange(hsv, (0, 85, 145), (14, 255, 255))
    m2 = cv2.inRange(hsv, (166, 85, 145), (179, 255, 255))
    mask = cv2.bitwise_or(m1, m2)
  elif color_hint == "green":
    mask = cv2.inRange(hsv, (38, 65, 135), (96, 255, 255))
  elif color_hint == "yellow":
    mask = cv2.inRange(hsv, (14, 85, 145), (36, 255, 255))
  else:
    return None

  # Close tiny LED dot gaps vertically & horizontally
  k = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
  mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k)
  num, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
  if num <= 1:
    return None

  digits = []
  for idx in range(1, num):
    x, y, w, h, area = map(int, stats[idx])
    if h < max(10, int(rh * 0.28)) or h > int(rh * 0.92):
      continue
    if w < 3 or w > int(h * 0.95):
      continue
    if area < 16:
      continue
    # Reject solid round lamp disks (very high fill & square aspect)
    fill = area / float(max(1, w * h))
    if 0.78 <= (w / float(h)) <= 1.25 and fill > 0.68:
      continue
    d_val = _classify_7seg_digit(mask[y:y + h, x:x + w])
    if d_val is not None:
      digits.append((x, y, w, h, d_val))

  if not digits:
    return None

  # Group horizontally adjacent digits of similar height & y-center
  digits.sort(key=lambda item: item[0])
  best_num = None
  for i, (x1, y1, w1, h1, d1) in enumerate(digits):
    # Try pairing with next digit on right
    if i + 1 < len(digits):
      x2, y2, w2, h2, d2 = digits[i + 1]
      gap = x2 - (x1 + w1)
      if (-2 <= gap <= max(h1, h2) * 0.65
          and abs((y1 + h1 * 0.5) - (y2 + h2 * 0.5)) <= max(h1, h2) * 0.25
          and 0.7 <= (h1 / float(h2)) <= 1.42):
        val = d1 * 10 + d2
        if 1 <= val <= 99:
          best_num = val
          break
  if best_num is None and len(digits) == 1:
    val = digits[0][4]
    if 1 <= val <= 9:
      best_num = val
  return best_num


class CountdownTracker:
  """Temporal lock: confirm LED countdown only after observing consistent -1s ticking."""

  def __init__(self):
    self._color: str = "none"
    self._samples: deque[tuple[float, int]] = deque(maxlen=8)
    self._locked_val: int = 0
    self._locked_ts: float = 0.0

  def reset(self):
    self._color = "none"
    self._samples.clear()
    self._locked_val = 0
    self._locked_ts = 0.0

  def update(self, now: float, color: str, raw_sec: int | None) -> tuple[int, bool]:
    if color not in ("red", "green", "yellow"):
      self.reset()
      return 0, False
    if color != self._color:
      self.reset()
      self._color = color

    # Expire old samples (> 3.0s)
    while self._samples and now - self._samples[0][0] > 3.0:
      self._samples.popleft()

    if raw_sec is not None and 1 <= raw_sec <= 99:
      # Check against prior samples for real -1s (or -2s over ~2s) tick confirmation
      for prev_t, prev_v in reversed(self._samples):
        dt = now - prev_t
        dv = prev_v - raw_sec
        if 0.65 <= dt <= 2.4 and 1 <= dv <= 2 and abs(dt - dv) <= 0.45:
          self._locked_val = raw_sec
          self._locked_ts = now
          break
      # Also keep existing lock refreshed if observation matches expected remaining
      if self._locked_val > 0 and self._locked_ts > 0:
        expected = self._locked_val - int(round(now - self._locked_ts))
        if abs(raw_sec - expected) <= 1:
          self._locked_val = raw_sec
          self._locked_ts = now
      self._samples.append((now, raw_sec))

    if self._locked_val > 0 and self._locked_ts > 0:
      elapsed = now - self._locked_ts
      if elapsed <= 3.5:
        rem = self._locked_val - int(elapsed)
        if rem >= 1:
          return rem, True
      self._locked_val = 0
      self._locked_ts = 0.0
    return 0, False


def parse_autoware_label(label: str) -> dict[str, str]:
  """Map Autoware 11-class label into {left, straight, right} phase colors."""
  phases = {"left": "none", "straight": "none", "right": "none"}
  if label == "green":
    phases["straight"] = "green"
  elif label == "yellow":
    phases["straight"] = "yellow"
  elif label == "red":
    phases["straight"] = "red"
  elif label == "left,red" or label == "red,up_left":
    phases["left"] = "green"
    phases["straight"] = "red"
  elif label == "left,red,straight":
    phases["left"] = "green"
    phases["straight"] = "green"
  elif label == "red,straight":
    phases["straight"] = "green"
    phases["left"] = "red"
  elif label == "red,right" or label == "red,up_right":
    phases["right"] = "green"
    phases["straight"] = "red"
  elif label == "red,right,straight":
    phases["straight"] = "green"
    phases["right"] = "green"
  return phases


class C3TrafficLightWorker:
  """C3 本地红绿灯多箭头 + 物理读秒识别工作线程（独立离线可用）。"""

  def __init__(self):
    self._lock = threading.Lock()
    self._latest_bgr: np.ndarray | None = None
    self._latest_ts: float = 0.0
    self._v_ego_mps: float = 0.0
    self._gear_park: bool = False
    self._egpu_active: bool = False
    self._thermal_paused: bool = False
    self._lib = None
    self._gpu_ready = False
    self._det_out = np.zeros(DET_ANCHORS * DET_COLS, dtype=np.float32)
    self._cls_out = np.zeros(CLS_CLASSES, dtype=np.float32)
    self._countdown = CountdownTracker()
    self._last_state: dict | None = None
    self._last_infer_ts: float = 0.0
    self._last_good_ts: float = 0.0
    self._seq = 0
    self._stop = threading.Event()
    self._thread = threading.Thread(target=self._run, name="c3-tl", daemon=True)
    self._thread.start()

  def should_run(self) -> bool:
    return self._egpu_active and not self._thermal_paused and not self._gear_park and self._has_models()

  def offer_frame(self, bgr: np.ndarray, ts: float | None = None,
                  v_ego_mps: float | None = None, gear_park: bool | None = None):
    if bgr is None:
      return
    with self._lock:
      self._latest_bgr = bgr
      self._latest_ts = ts if ts is not None else time.monotonic()
      if v_ego_mps is not None and math.isfinite(v_ego_mps):
        self._v_ego_mps = max(0.0, float(v_ego_mps))
      if gear_park is not None:
        self._gear_park = bool(gear_park)

  def _has_models(self) -> bool:
    return (os.path.isfile(_LIB_PATH)
            and os.path.isfile(_DET_MODEL)
            and os.path.isfile(_CLS_MODEL))

  def _init_gpu(self) -> bool:
    if self._gpu_ready:
      return True
    if not self._has_models():
      return False
    try:
      lib = ctypes.CDLL(_LIB_PATH)
      lib.c3v_init_single.argtypes = [
        ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
      ]
      lib.c3v_init_single.restype = ctypes.c_int
      lib.c3v_run_single.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
      lib.c3v_run_single.restype = ctypes.c_int
      lib.c3v_close.argtypes = [ctypes.c_int]
      ok1 = lib.c3v_init_single(
        SLOT_DET, _DET_MODEL.encode(), _DET_CACHE.encode(),
        3 * DET_SIZE * DET_SIZE, DET_ANCHORS * DET_COLS, 1, 2,
      )
      ok2 = lib.c3v_init_single(
        SLOT_CLS, _CLS_MODEL.encode(), _CLS_CACHE.encode(),
        3 * CLS_SIZE * CLS_SIZE, CLS_CLASSES, 1, 2,
      )
      if ok1 and ok2:
        self._lib = lib
        self._gpu_ready = True
        print("[c3_tl] Adreno 630 MNN-FP16 traffic light models ready (YOLOX-s + MobileNetV2)")
        return True
      if ok1:
        lib.c3v_close(SLOT_DET)
      if ok2:
        lib.c3v_close(SLOT_CLS)
    except Exception as exc:
      print(f"[c3_tl] GPU init failed: {exc}")
    return False

  def _close_gpu(self):
    if self._gpu_ready and self._lib is not None:
      try:
        self._lib.c3v_close(SLOT_DET)
        self._lib.c3v_close(SLOT_CLS)
      except Exception:
        pass
    self._gpu_ready = False

  def _target_period(self, now: float) -> float:
    if self._gear_park:
      return 1.5
    if self._v_ego_mps > HIGHWAY_SLEEP_MPS:
      return 2.0  # 高速极低频防龙门架误报
    if self._v_ego_mps < 1.2 or (now - self._last_good_ts < 2.0):
      return 0.16  # 停车等灯或刚见到红绿灯 -> ~6Hz
    return 0.30    # 城区常规 -> ~3.3Hz

  def _write_state(self, state: dict):
    self._last_state = state
    try:
      raw = json.dumps(state, separators=(",", ":")).encode("utf-8")
      with open(SHM_TL_TMP, "wb") as f:
        f.write(raw)
      os.replace(SHM_TL_TMP, SHM_TL_STATE)
    except Exception:
      pass

  def _infer_once(self, bgr: np.ndarray, now: float) -> dict:
    t0 = time.perf_counter()
    h, w = bgr.shape[:2]
    # Top-sky ROI crop (0..58% height, 8..92% width) preserves far small lights
    ry0, ry1 = 0, max(32, int(h * 0.58))
    rx0, rx1 = int(w * 0.08), max(32, int(w * 0.92))
    crop = bgr[ry0:ry1, rx0:rx1]
    ch, cw = crop.shape[:2]
    det_bgr = cv2.resize(crop, (DET_SIZE, DET_SIZE), interpolation=cv2.INTER_AREA)

    # Verified Autoware YOLOX-s preprocessing: BGR 0..255 float32 NCHW
    det_in = np.ascontiguousarray(det_bgr.astype(np.float32).transpose(2, 0, 1)[None])
    ok = self._lib.c3v_run_single(SLOT_DET, det_in.ctypes.data, self._det_out.ctypes.data)
    if not ok:
      return self._empty_state(now, 0.0)

    dets = _decode_yolox(self._det_out, score_thr=0.38, max_dets=4)
    if not dets:
      cd, cd_ok = self._countdown.update(now, "none", None)
      return self._empty_state(now, (time.perf_counter() - t0) * 1000.0)

    # Sort detections left-to-right for multi-housing Chinese intersections
    dets.sort(key=lambda d: d["cx"])
    classified = []
    for d in dets:
      # Map back to original high-res crop for sharper classifier + 7-seg OCR!
      ox1 = max(0, int(d["x1"] / DET_SIZE * cw))
      oy1 = max(0, int(d["y1"] / DET_SIZE * ch))
      ox2 = min(cw, max(ox1 + 4, int(d["x2"] / DET_SIZE * cw)))
      oy2 = min(ch, max(oy1 + 4, int(d["y2"] / DET_SIZE * ch)))
      patch = crop[oy1:oy2, ox1:ox2]
      if patch.size == 0:
        continue
      cls_bgr = cv2.resize(patch, (CLS_SIZE, CLS_SIZE), interpolation=cv2.INTER_LINEAR)
      cls_rgb = cv2.cvtColor(cls_bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
      cls_in = np.ascontiguousarray(((cls_rgb - _IMAGENET_MEAN) / _IMAGENET_STD).transpose(2, 0, 1)[None])
      if not self._lib.c3v_run_single(SLOT_CLS, cls_in.ctypes.data, self._cls_out.ctypes.data):
        continue
      top_i = int(np.argmax(self._cls_out))
      prob = float(self._cls_out[top_i])
      label = CLS_LABELS[top_i]
      if prob < 0.45 or label == "unknown":
        continue
      classified.append({
        "box": [round((rx0 + ox1) / w, 4), round((ry0 + oy1) / h, 4),
                round((rx0 + ox2) / w, 4), round((ry0 + oy2) / h, 4)],
        "det_score": round(d["score"], 3),
        "label": label,
        "prob": round(prob, 3),
        "cx_norm": (rx0 + 0.5 * (ox1 + ox2)) / w,
        "area": (ox2 - ox1) * (oy2 - oy1),
        "orig_rect": (ox1, oy1, ox2, oy2),
      })

    if not classified:
      self._countdown.update(now, "none", None)
      return self._empty_state(now, (time.perf_counter() - t0) * 1000.0)

    # Fuse phases: prefer center-most large housing as primary; map multi-box left/straight/right
    phases = {"left": "none", "straight": "none", "right": "none"}
    if len(classified) == 1:
      phases = parse_autoware_label(classified[0]["label"])
      primary_item = classified[0]
    else:
      # Multi-housing intersection (common in China: separate left + straight + right bars)
      primary_item = max(classified, key=lambda c: c["area"] * (1.2 - abs(c["cx_norm"] - 0.5)))
      for idx, item in enumerate(classified):
        p_map = parse_autoware_label(item["label"])
        col = p_map["straight"] if p_map["straight"] != "none" else (
          p_map["left"] if p_map["left"] != "none" else p_map["right"]
        )
        if len(classified) == 2:
          if idx == 0 and item["cx_norm"] < 0.46:
            phases["left"] = col
          else:
            phases["straight"] = col
        else:
          if idx == 0:
            phases["left"] = col
          elif idx == len(classified) - 1:
            phases["right"] = col
          else:
            phases["straight"] = col
        # Also honor explicit arrow labels
        if p_map["left"] != "none" and phases["left"] == "none":
          phases["left"] = p_map["left"]
        if p_map["right"] != "none" and phases["right"] == "none":
          phases["right"] = p_map["right"]

    primary_color = (
      phases["straight"] if phases["straight"] != "none"
      else phases["left"] if phases["left"] != "none"
      else phases["right"]
    )

    # 7-segment LED countdown search around primary housing (expand left/right by 1.1x width)
    ox1, oy1, ox2, oy2 = primary_item["orig_rect"]
    pw, ph = ox2 - ox1, oy2 - oy1
    ex1 = max(0, ox1 - int(pw * 1.1))
    ex2 = min(cw, ox2 + int(pw * 1.1))
    ey1 = max(0, oy1 - int(ph * 0.25))
    ey2 = min(ch, oy2 + int(ph * 0.35))
    raw_cd = detect_led_countdown(crop[ey1:ey2, ex1:ex2], primary_color)
    countdown, cd_confirmed = self._countdown.update(now, primary_color, raw_cd)

    self._seq += 1
    self._last_good_ts = now
    infer_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
      "ready": True,
      "visible": primary_color in ("red", "yellow", "green"),
      "seq": self._seq,
      "mono_ns": time.monotonic_ns(),
      "source": "c3_mnn_tl",
      "primaryColor": primary_color,
      "countdown": countdown if cd_confirmed else 0,
      "countdownConfirmed": cd_confirmed,
      "phases": phases,
      "inferMs": infer_ms,
      "boxes": [{k: v for k, v in c.items() if k != "orig_rect"} for c in classified],
    }

  def _empty_state(self, now: float, infer_ms: float) -> dict:
    return {
      "ready": True,
      "visible": False,
      "seq": self._seq,
      "mono_ns": time.monotonic_ns(),
      "source": "c3_mnn_tl",
      "primaryColor": "none",
      "countdown": 0,
      "countdownConfirmed": False,
      "phases": {"left": "none", "straight": "none", "right": "none"},
      "inferMs": round(infer_ms, 1),
      "boxes": [],
    }

  def _run(self):
    last_env_check = 0.0
    sm = None
    try:
      import openpilot.cereal.messaging as messaging
      sm = messaging.SubMaster(["carState"])
    except Exception:
      sm = None
    while not self._stop.is_set():
      now = time.monotonic()
      if sm is not None:
        try:
          sm.update(0)
          if sm.updated.get("carState", False):
            cs = sm["carState"]
            self._v_ego_mps = max(0.0, float(cs.vEgo))
            self._gear_park = str(cs.gearShifter) in ("park", "reverse")
        except Exception:
          pass
      if now - last_env_check >= 2.0:
        last_env_check = now
        self._egpu_active = _is_egpu_active()
        temp = _read_max_soc_temp_c()
        if not self._thermal_paused and temp >= TEMP_PAUSE_C:
          self._thermal_paused = True
        elif self._thermal_paused and temp <= TEMP_RESUME_C:
          self._thermal_paused = False

      if not self._egpu_active or self._thermal_paused or self._gear_park:
        if self._gpu_ready and not self._egpu_active:
          self._close_gpu()
        time.sleep(0.5)
        continue

      period = self._target_period(now)
      if now - self._last_infer_ts < period:
        time.sleep(0.03)
        continue

      with self._lock:
        bgr = self._latest_bgr
        ts = self._latest_ts
      if bgr is None or now - ts > 1.5:
        time.sleep(0.15)
        continue

      if not self._gpu_ready and not self._init_gpu():
        time.sleep(5.0)
        continue

      self._last_infer_ts = now
      try:
        state = self._infer_once(bgr, now)
        self._write_state(state)
      except Exception as exc:
        print(f"[c3_tl] infer error: {exc}")
        time.sleep(0.5)

  def stop(self):
    self._stop.set()
    self._close_gpu()
