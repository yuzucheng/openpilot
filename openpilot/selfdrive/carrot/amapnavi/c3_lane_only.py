#!/usr/bin/env python3
"""C3 Adreno 630 自适应单模型车道线分担模块 (lane_mnn3.mnn).

三芯协同分工设计：
  - 外置显卡 (RX 9060 XT): 独占驾驶大模型 modeld (20.0fps 零丢帧)。
  - C3 内置 Adreno 630 GPU: 仅在检测到 UsbGpuActive==1（外置显卡已接管 modeld、
    Adreno 630 彻底空闲）且 SoC 温度 < 79°C 时自动唤醒，只跑 1 个轻量虚实线模型
    (lane_mnn3.mnn, ~93ms @ ~1.5Hz ≈ 14% GPU 占空比)：
      1) 关掉 App 时也能在 C3 本地独立完成「实线禁变道」离线保护；
      2) 开着 App 时通过 /vision.json 把虚实线结果同步给车机盒子，替盒子甩掉一半
         GPU 负载，让 6225 盒子腾出算力拉满 VEHICLE + LSTR + CONE 全模型。
  - 普通无外置显卡 C3: UsbGpuActive != 1 时本模块彻底休眠（零 GPU、零内存、零 CPU）。
"""

import ctypes
import glob
import json
import os
import threading
import time

import cv2
import numpy as np

SHM_VISION_STATE = "/dev/shm/c3_vision_state.json"
SHM_VISION_TMP = "/dev/shm/c3_vision_state.json.tmp"
USB_GPU_PARAM = "/data/params/d/UsbGpuActive"

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_BIN_DIR = os.path.join(_BASE_DIR, "vision_bin")
_LIB_PATH = os.path.join(_BIN_DIR, "libc3_vision.so")
_MODEL_PATH = os.path.join(_BIN_DIR, "lane_mnn3.mnn")
_CACHE_PATH = os.path.join(_BIN_DIR, "lane_mnn3.clcache")

INPUT_SIZE = 416
PROTO_SIZE = 104
NUM_ANCHORS = 3549
NUM_CLASSES = 6
OUT0_ELEMS = 42 * NUM_ANCHORS
OUT1_ELEMS = 32 * PROTO_SIZE * PROTO_SIZE

# 0, 2, 5 -> 实线 (1); 1 -> 虚线 (0); 3, 4 -> 忽略
SOLID_CLASSES = (0, 2, 5)
VALID_CLASSES = (0, 1, 2, 5)

# 目标推理节拍：外置显卡 C3 ~1.5Hz (0.65s)，普通 C3 1.0Hz (1.0s) 减少对 modeld 干扰
TARGET_PERIOD_EGPU_S = 0.65
TARGET_PERIOD_STOCK_S = 1.00
TEMP_PAUSE_C = 82.0
TEMP_RESUME_C = 78.0
MIN_CAM_FRAMES_BEFORE_INIT = 10
APP_OFFLINE_GRACE_S = 8.0
APP_OFFLOAD_HOLD_S = 10.0


def _read_max_soc_temp_c() -> float:
  max_c = 0.0
  for p in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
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


class _LaneFilter:
  """非对称线型滤波：实线 2 帧快确认，非实线 8 帧慢释放（与 App 端口径一致）。"""

  def __init__(self):
    self.value = -1
    self.inited = False
    self.solid_cnt = 0
    self.clear_cnt = 0

  def update(self, raw: int) -> int:
    if not self.inited:
      self.inited = True
      self.value = raw
      return self.value
    if raw == 1:
      self.solid_cnt += 1
      self.clear_cnt = 0
      if self.solid_cnt >= 2:
        self.value = 1
    else:
      self.clear_cnt += 1
      self.solid_cnt = 0
      if self.clear_cnt >= 8:
        self.value = raw
    return self.value


def _postprocess_lane(out0: np.ndarray, out1: np.ndarray, conf_thr: float = 0.25, iou_thr: float = 0.50):
  preds = out0.reshape(42, NUM_ANCHORS)
  cls_scores = preds[4:10, :]
  best_cls = np.argmax(cls_scores, axis=0)
  best_score = cls_scores[best_cls, np.arange(NUM_ANCHORS)]
  keep_idx = np.where(best_score >= conf_thr)[0]
  if keep_idx.size == 0:
    return -1, -1, []

  order = keep_idx[np.argsort(-best_score[keep_idx])]
  cx = preds[0, order]
  cy = preds[1, order]
  bw = preds[2, order]
  bh = preds[3, order]
  x1 = cx - 0.5 * bw
  y1 = cy - 0.5 * bh
  x2 = cx + 0.5 * bw
  y2 = cy + 0.5 * bh
  areas = np.maximum(0.0, bw * bh)
  cids = best_cls[order]
  scores = best_score[order]

  kept = []
  for i in range(order.size):
    ci = int(cids[i])
    suppressed = False
    for j in kept:
      if int(cids[j]) != ci:
        continue
      ix1 = max(x1[i], x1[j])
      iy1 = max(y1[i], y1[j])
      ix2 = min(x2[i], x2[j])
      iy2 = min(y2[i], y2[j])
      iw = ix2 - ix1
      ih = iy2 - iy1
      if iw > 0.0 and ih > 0.0:
        inter = iw * ih
        union = areas[i] + areas[j] - inter
        if union > 0.0 and (inter / union) > iou_thr:
          suppressed = True
          break
    if not suppressed:
      kept.append(i)

  if not kept:
    return -1, -1, []

  proto = out1.reshape(32, PROTO_SIZE, PROTO_SIZE)
  proto_lo = proto[:, 50:, :]  # 只算下半屏 y=50..103，省一半计算量
  center_x = PROTO_SIZE * 0.5

  left_candidates = []
  right_candidates = []
  packed_lines = []

  for i in kept:
    cid = int(cids[i])
    if cid not in VALID_CLASSES:
      continue
    sc = float(scores[i])
    coeff = preds[10:42, order[i]]
    # mask_lo: shape (54, 104) 对应 y=50..103
    mask_lo = np.tensordot(coeff, proto_lo, axes=(0, 0)) > 0.0

    bx0 = max(0, min(PROTO_SIZE - 1, int((x1[i] / INPUT_SIZE) * PROTO_SIZE)))
    bx1 = max(0, min(PROTO_SIZE - 1, int((x2[i] / INPUT_SIZE) * PROTO_SIZE)))
    by0 = max(50, min(PROTO_SIZE - 1, int((y1[i] / INPUT_SIZE) * PROTO_SIZE)))
    by1 = max(50, min(PROTO_SIZE - 1, int((y2[i] / INPUT_SIZE) * PROTO_SIZE)))
    if bx0 > bx1 or by0 > by1:
      continue

    clipped = np.zeros_like(mask_lo, dtype=np.bool_)
    clipped[by0 - 50 : by1 - 50 + 1, bx0 : bx1 + 1] = mask_lo[by0 - 50 : by1 - 50 + 1, bx0 : bx1 + 1]

    # 1) 找最底部有效行 (y >= 52) 判定左右自车车道线
    bottom = -1
    cx_bottom = 0.0
    for y in range(PROTO_SIZE - 1, 51, -1):
      xs = np.flatnonzero(clipped[y - 50])
      if xs.size > 0:
        bottom = y
        cx_bottom = float(xs.mean())
        break
    if bottom >= 52:
      if cx_bottom < center_x:
        left_candidates.append((cid, bottom, cx_bottom))
      else:
        right_candidates.append((cid, bottom, cx_bottom))

    # 2) 打包给 App sr-vision.js 的 26 采样点 [classId, int(score*100), x_y50, x_y52, ..., x_y100]
    if sc >= 0.35:
      row = [cid, int(sc * 100)]
      for y in range(50, 101, 2):
        xs = np.flatnonzero(clipped[y - 50])
        row.append(round(float(xs.mean()), 1) if xs.size > 0 else -1)
      packed_lines.append(row)

  def _pick_nearest(cands):
    if not cands:
      return -1
    best = min(cands, key=lambda item: (item[2] - center_x) ** 2 + 2.0 * (item[1] - (PROTO_SIZE - 1)) ** 2)
    return 1 if best[0] in SOLID_CLASSES else 0

  return _pick_nearest(left_candidates), _pick_nearest(right_candidates), packed_lines


class C3AdaptiveLaneWorker:
  """单模型自适应车道线推理工作线程，仅在 UsbGpuActive==1 时激活。"""

  def __init__(self):
    self._lock = threading.Lock()
    self._latest_bgr = None
    self._latest_ts = 0.0
    self._cam_frames = 0
    self._bin_ready_cache = False
    self._bin_check_ts = 0.0
    self._egpu_active = False
    self._last_app_seen = 0.0
    self._last_app_self_ok = 0.0
    self._last_offload_req = 0.0
    self._thermal_paused = False
    self._lib = None
    self._gpu_ready = False
    self._init_failed_until = 0.0
    self._left_flt = _LaneFilter()
    self._right_flt = _LaneFilter()
    self._in_buf = np.empty((3, INPUT_SIZE, INPUT_SIZE), dtype=np.float32)
    self._out0 = np.empty(OUT0_ELEMS, dtype=np.float32)
    self._out1 = np.empty(OUT1_ELEMS, dtype=np.float32)
    self._thread = None

  def notify_app_poll(self, want_offload: bool, explicit_self_ok: bool = False):
    """由 lane.py 每次收到 App 请求时上报：
    - want_offload=True: App 跑不动了，按需唤醒 C3 分担 LANE；
    - want_offload=False: App 自己能跑满 4 模型，C3 零负载休眠（explicit_self_ok=True 时立刻交还控制权）。
    """
    now = time.monotonic()
    self._last_app_seen = now
    if want_offload:
      self._last_offload_req = now
    else:
      self._last_app_self_ok = now
      if explicit_self_ok:
        self._last_offload_req = 0.0

  def _has_binary(self) -> bool:
    now = time.monotonic()
    if now - self._bin_check_ts < 5.0:
      return self._bin_ready_cache
    self._bin_check_ts = now
    self._bin_ready_cache = os.path.exists(_LIB_PATH) and os.path.exists(_MODEL_PATH)
    egpu = False
    try:
      if os.path.exists(USB_GPU_PARAM):
        with open(USB_GPU_PARAM, "r") as f:
          egpu = f.read().strip() == "1"
    except Exception:
      pass
    self._egpu_active = egpu
    return self._bin_ready_cache

  def should_run(self) -> bool:
    """按需唤醒判断（不限制外置显卡）：
    1) 无本地引擎二进制 -> False；
    2) App 明确请求分担 (want=lane / offload=1, 10s 内) -> True；
    3) App 在线且明确能自己跑满 (offload=0, 8s 内) -> False（C3 零负载休眠）；
    4) App 未连接/已关闭 (>8s 无心跳) -> True（C3 本地离线保实线）。
    """
    if not self._has_binary():
      return False
    now = time.monotonic()
    if (now - self._last_offload_req) <= APP_OFFLOAD_HOLD_S:
      return True
    if (now - self._last_app_self_ok) <= APP_OFFLINE_GRACE_S:
      return False
    return True

  def start(self):
    if self._thread is None:
      self._thread = threading.Thread(target=self._loop, name="c3_lane_only", daemon=True)
      self._thread.start()

  def offer_bgr(self, bgr: np.ndarray):
    """由 lane.py camera_thread 投递最新 642x402 BGR 帧（零拷贝引用，非阻塞）。"""
    self._cam_frames += 1
    if not self.should_run():
      return
    with self._lock:
      self._latest_bgr = bgr
      self._latest_ts = time.monotonic()

  def _init_gpu(self) -> bool:
    if self._gpu_ready:
      return True
    now = time.monotonic()
    if now < self._init_failed_until:
      return False
    try:
      # 预加载 libMNN.so 与 libMNN_CL.so（RTLD_GLOBAL 确保 OpenCL 后端自动注册）
      for dep in ("libMNN.so", "libMNN_CL.so"):
        dep_path = os.path.join(_BIN_DIR, dep)
        if os.path.exists(dep_path):
          ctypes.CDLL(dep_path, mode=ctypes.RTLD_GLOBAL)
      lib = ctypes.CDLL(_LIB_PATH)
      lib.c3v_init.argtypes = [
        ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int,
      ]
      lib.c3v_init.restype = ctypes.c_int
      lib.c3v_run.argtypes = [
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_float),
        ctypes.POINTER(ctypes.c_float),
        ctypes.POINTER(ctypes.c_float),
      ]
      lib.c3v_run.restype = ctypes.c_int
      lib.c3v_close.argtypes = [ctypes.c_int]
      ok = lib.c3v_init(
        0,
        _MODEL_PATH.encode("utf-8"),
        _CACHE_PATH.encode("utf-8"),
        3 * INPUT_SIZE * INPUT_SIZE,
        OUT0_ELEMS,
        OUT1_ELEMS,
      )
      if ok == 1:
        self._lib = lib
        self._gpu_ready = True
        print("[c3_lane_only] Adreno 630 OpenCL FP16 lane_mnn3 初始化成功 (单模型自适应模式)")
        return True
    except Exception as e:
      print(f"[c3_lane_only] OpenCL 初始化失败: {e}")
    self._init_failed_until = now + 30.0
    return False

  def _close_gpu(self):
    if self._gpu_ready and self._lib is not None:
      try:
        self._lib.c3v_close(0)
      except Exception:
        pass
    self._gpu_ready = False

  def _write_shm(self, raw_l: int, raw_r: int, flt_l: int, flt_r: int, lines: list, lane_ms: int):
    payload = {
      "ready": True,
      "hasLane": True,
      "src": "c3_lane",
      "mono_ns": time.monotonic_ns(),
      "stamp": int(time.time() * 1000),
      "rgb": True,
      "laneMs": lane_ms,
      "leftType": raw_l,
      "rightType": raw_r,
      "lane_valid": True,
      "left_lane": flt_l,
      "right_lane": flt_r,
      "lines": lines,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    with open(SHM_VISION_TMP, "wb") as f:
      f.write(raw)
    os.replace(SHM_VISION_TMP, SHM_VISION_STATE)

  def _loop(self):
    last_frame_ts = 0.0
    last_temp_ts = 0.0
    while True:
      try:
        if not self.should_run():
          if self._gpu_ready:
            self._close_gpu()
          time.sleep(2.0)
          continue

        # 温控自适应保护：>=79°C 暂停释放 GPU，<=75°C 自动恢复
        now = time.monotonic()
        if now - last_temp_ts >= 3.0:
          last_temp_ts = now
          temp_c = _read_max_soc_temp_c()
          if not self._thermal_paused and temp_c >= TEMP_PAUSE_C:
            self._thermal_paused = True
            print(f"[c3_lane_only] SoC 温度 {temp_c:.1f}°C >= {TEMP_PAUSE_C}°C，暂停 C3 车道线推理交由盒子接管")
          elif self._thermal_paused and temp_c <= TEMP_RESUME_C:
            self._thermal_paused = False
            print(f"[c3_lane_only] SoC 温度回落至 {temp_c:.1f}°C，恢复 C3 车道线分担")

        if self._thermal_paused:
          time.sleep(1.5)
          continue

        with self._lock:
          bgr = self._latest_bgr
          fts = self._latest_ts
          cam_frames = self._cam_frames

        if bgr is None or cam_frames < MIN_CAM_FRAMES_BEFORE_INIT or fts <= last_frame_ts:
          time.sleep(0.1)
          continue

        if not self._init_gpu():
          time.sleep(2.0)
          continue

        t0 = time.monotonic()
        last_frame_ts = fts
        resized = cv2.resize(bgr, (INPUT_SIZE, INPUT_SIZE), interpolation=cv2.INTER_LINEAR)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        np.divide(rgb.transpose(2, 0, 1), 255.0, out=self._in_buf, casting="unsafe")

        ok = self._lib.c3v_run(
          0,
          self._in_buf.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
          self._out0.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
          self._out1.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        )
        if ok == 1:
          raw_l, raw_r, lines = _postprocess_lane(self._out0, self._out1)
          flt_l = self._left_flt.update(raw_l)
          flt_r = self._right_flt.update(raw_r)
          lane_ms = int((time.monotonic() - t0) * 1000)
          self._write_shm(raw_l, raw_r, flt_l, flt_r, lines, lane_ms)

        elapsed = time.monotonic() - t0
        period = TARGET_PERIOD_EGPU_S if self._egpu_active else TARGET_PERIOD_STOCK_S
        sleep_s = period - elapsed
        if sleep_s > 0.02:
          time.sleep(sleep_s)
      except Exception as e:
        print(f"[c3_lane_only] loop error: {e}")
        time.sleep(1.0)
