"""Pure-Python custom default parameters with vehicle-specific profile support.

Other vehicles always keep stock/factory defaults on fresh install and reset.
When the device matches a configured vehicle profile (e.g., Hyundai Santa Fe
2019-20 by model/fingerprint or hashed VIN), its tuned profile is applied once
automatically without overwriting values the user has already customized.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


# Branch-wide tuned defaults applied to all vehicles on fresh install / reset.
# Hardware-specific and EPS-torque-specific parameters stay scoped below.
GLOBAL_DEFAULTS: dict[str, Any] = {
  "AutoCruiseControl": 1,
  "AutoCurveSpeedFactor": 150,
  "AutoEngage": 2,
  "AutoGasTokSpeed": 30,
  "AutoNaviCountDownMode": 0,
  "AutoNaviSpeedCtrlEnd": 10,
  "AutoNaviSpeedCtrlMode": 3,
  "AutoNaviSpeedDecelRate": 80,
  "AutoNaviSpeedSafetyFactor": 100,
  "AutoRoadSpeedAdjust": -1,
  "AutoRoadSpeedLimitOffset": 0,
  "AutoSpeedUptoRoadSpeedLimit": 100,
  "AutoTurnControl": 2,
  "CruiseEcoControl": 0,
  "CruiseMaxVals0": 110,
  "CruiseMaxVals1": 120,
  "CruiseMaxVals2": 115,
  "CruiseMaxVals3": 75,
  "CruiseMaxVals4": 45,
  "CruiseMaxVals5": 30,
  "CruiseMaxVals6": 25,
  "CruiseSpeedUnit": 5,
  "CruiseSpeedUnitBasic": 5,
  "DisableDM": 1,
  "DriverMonitoringEnabled": False,
  "LaneChangeBsd": 1,
  "LaneLineCheck": 1,
  "LatMpcAccelCost": 30,
  "LatMpcInputOffset": 0,
  "LatMpcPathCost": 350,
  "LatSmoothSec": 15,
  "LongitudinalPersonality": 2,
  "LongitudinalPersonalityMax": 4,
  "MyDrivingMode": 1,
  "OnnxBsdThreshold": 45,
  "ShowPathColor": 12,
  "ShowPathColorCruiseOff": 1,
  "ShowPathMode": 16,
  "ShowPathModeLane": 16,
  "SoundVolumeAdjustEngage": 120,
  "StopDistanceCarrot": 600,
  "TFollowDecelBoost": 50,
  "TFollowGap1": 100,
  "TFollowGap2": 110,
  "TFollowGap3": 130,
  "TFollowGap4": 150,
  "TrafficStopDistanceAdjust": 100,
  "TurnSpeedControlMode": 2,
  "UseLaneLineCurveSpeed": 20,
  "UseLaneLineSpeed": 0,
  "VEgoStopping": 75,
}

# Brand-level defaults (applied once when matching vehicle brand is detected).
BRAND_DEFAULTS: dict[str, dict[str, Any]] = {
  "HYUNDAI": {
    "NNFF": 1,
  },
  "HONDA": {
    "NNFF": 1,
    "SpeedFromPCM": 3,
  },
}

# Vehicle-specific tuning & hardware defaults keyed by canonical profile ID.
CAR_PROFILE_ALIASES: dict[str, str] = {
  "HYUNDAI_SANTA_FE": "HYUNDAI_SANTA_FE",
  "HYUNDAI SANTA FE 2019-20": "HYUNDAI_SANTA_FE",
}

# Privacy-safe SHA-256 prefix (16 hex chars) of owner vehicle VIN -> profile ID.
CAR_PROFILE_VIN_HASHES: dict[str, str] = {
  "c1c0605291078b71": "HYUNDAI_SANTA_FE",
}

CAR_PROFILE_DEFAULTS: dict[str, dict[str, Any]] = {
  "HYUNDAI_SANTA_FE": {
    "EnableCornerRadar": 2,
    "EnableEscc": 1,
    "EnableRadarTracks": 3,
    "LateralTorqueAccelFactor": 3100,
    "LateralTorqueCustom": 1,
    "LateralTorqueFriction": 35,
    "LateralTorqueKd": 6,
    "LateralTorqueKf": 94,
    "LateralTorqueKpV": 72,
    "NNFF": 1,
  },
}


def _to_text(value: Any) -> str:
  if value is None:
    return ""
  if isinstance(value, (bytes, bytearray, memoryview)):
    return bytes(value).decode("utf-8", "ignore").strip()
  return str(value).strip()


def _normalize_scalar(value: Any) -> str:
  if isinstance(value, bool):
    return "1" if value else "0"
  text = _to_text(value)
  low = text.lower()
  if low == "true":
    return "1"
  if low == "false":
    return "0"
  return text


def _same_value(a: Any, b: Any) -> bool:
  if a is None or b is None:
    return False
  return _normalize_scalar(a) == _normalize_scalar(b)


def _put_typed(params: Any, key: str, value: Any) -> None:
  if isinstance(value, bool):
    params.put_bool(key, value)
  elif isinstance(value, int):
    params.put_int(key, value)
  else:
    params.put(key, str(value))


def _default_marker_path(params: Any) -> Path | None:
  getter = getattr(params, "get_param_path", None)
  if not callable(getter):
    return None
  try:
    param_path = Path(getter())
  except Exception:
    return None
  return param_path.parent / ".custom_car_profiles.json"


def _read_applied_profiles(path: Path | None) -> dict[str, bool]:
  if path is None or not path.exists():
    return {}
  try:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(k): bool(v) for k, v in data.items()} if isinstance(data, dict) else {}
  except (OSError, ValueError):
    return {}


def _write_applied_profiles(path: Path | None, data: dict[str, bool]) -> None:
  if path is None:
    return
  try:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".custom_car_profiles-", dir=path.parent)
    try:
      with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
      os.replace(tmp_name, path)
    finally:
      if os.path.exists(tmp_name):
        os.unlink(tmp_name)
  except OSError:
    pass


def _match_profile(name: str) -> str | None:
  key = name.strip().upper()
  return CAR_PROFILE_ALIASES.get(key)


def _match_brand(name: str) -> str | None:
  key = name.strip().upper()
  if key.startswith("HYUNDAI"):
    return "HYUNDAI"
  if key.startswith("HONDA") or key.startswith("ACURA"):
    return "HONDA"
  return None


def _match_vin(vin: str) -> str | None:
  cleaned = vin.strip()
  if not cleaned:
    return None
  digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]
  return CAR_PROFILE_VIN_HASHES.get(digest)


def detect_car_profile(params: Any) -> str | None:
  """Return canonical vehicle profile ID (specific model or brand), else None."""
  brand_fallback: str | None = None
  for key in ("CarSelected3", "CarName"):
    try:
      val = _to_text(params.get(key))
    except Exception:
      val = ""
    if val and val.upper() != "MOCK":
      profile = _match_profile(val)
      if profile is not None:
        return profile
      if brand_fallback is None:
        brand_fallback = _match_brand(val)

  try:
    cp_bytes = params.get("CarParamsPersistent")
  except Exception:
    cp_bytes = None
  if cp_bytes:
    try:
      from openpilot.cereal import car
      with car.CarParams.from_bytes(cp_bytes) as cp:
        profile = _match_profile(str(cp.carFingerprint))
        if profile is not None:
          return profile
        profile = _match_vin(str(getattr(cp, "carVin", "")))
        if profile is not None:
          return profile
        if brand_fallback is None:
          brand_fallback = _match_brand(str(cp.carFingerprint)) or _match_brand(str(getattr(cp, "brand", "")))
    except Exception:
      pass
  return brand_fallback


def apply_global_defaults(params: Any, *, force: bool = False) -> list[str]:
  """Populate unset global defaults without overriding existing user values."""
  applied: list[str] = []
  for key, value in GLOBAL_DEFAULTS.items():
    try:
      current = params.get(key)
    except Exception:
      continue
    if force or current is None:
      try:
        _put_typed(params, key, value)
        applied.append(key)
      except Exception:
        continue
  return applied


def apply_car_profile_defaults(
  params: Any,
  *,
  force: bool = False,
  marker_path: Path | None = None,
) -> tuple[str | None, list[str]]:
  """Apply vehicle-specific or brand-specific defaults once when detected.

  Values already customized away from stock defaults are never overwritten
  unless force=True.
  """
  profile = detect_car_profile(params)
  if profile is None:
    return None, []
  profile_defaults = CAR_PROFILE_DEFAULTS.get(profile) or BRAND_DEFAULTS.get(profile)
  if not profile_defaults:
    return None, []

  marker = marker_path if marker_path is not None else _default_marker_path(params)
  applied_profiles = _read_applied_profiles(marker)
  if not force and applied_profiles.get(profile):
    return profile, []

  written: list[str] = []
  for key, value in profile_defaults.items():
    try:
      current = params.get(key)
      stock_default = params.get_default_value(key)
    except Exception:
      continue
    if force or current is None or _same_value(current, stock_default):
      try:
        _put_typed(params, key, value)
        written.append(key)
      except Exception:
        continue

  applied_profiles[profile] = True
  _write_applied_profiles(marker, applied_profiles)
  return profile, written
