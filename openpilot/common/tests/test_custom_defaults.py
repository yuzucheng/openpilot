from openpilot.common.custom_defaults import (
  BRAND_DEFAULTS,
  CAR_PROFILE_DEFAULTS,
  CAR_PROFILE_VIN_HASHES,
  GLOBAL_DEFAULTS,
  _match_vin,
  apply_car_profile_defaults,
  apply_global_defaults,
  detect_car_profile,
)


class FakeParams:
  def __init__(self, stock_defaults, initial=None, param_dir=None):
    self._stock = dict(stock_defaults)
    self._values = dict(initial or {})
    self._param_dir = param_dir

  def get(self, key):
    return self._values.get(key)

  def get_default_value(self, key):
    return self._stock.get(key)

  def put(self, key, value):
    self._values[key] = str(value)

  def put_int(self, key, value):
    self._values[key] = str(int(value))

  def put_bool(self, key, value):
    self._values[key] = "1" if value else "0"

  def get_param_path(self):
    return str(self._param_dir) if self._param_dir is not None else ""


def test_global_defaults_cover_branch_experience_but_exclude_car_specific_hw():
  assert GLOBAL_DEFAULTS["DisableDM"] == 1
  assert GLOBAL_DEFAULTS["DriverMonitoringEnabled"] is False
  assert GLOBAL_DEFAULTS["AutoCurveSpeedFactor"] == 150
  assert GLOBAL_DEFAULTS["UseLaneLineSpeed"] == 0
  # Hardware & EPS torque params and NNFF must NOT be in GLOBAL_DEFAULTS
  for forbidden in (
    "NNFF",
    "LateralTorqueCustom",
    "LateralTorqueAccelFactor",
    "LateralTorqueKpV",
    "EnableCornerRadar",
    "EnableEscc",
    "EnableRadarTracks",
  ):
    assert forbidden not in GLOBAL_DEFAULTS

  stock = {k: "0" for k in GLOBAL_DEFAULTS}
  params = FakeParams(stock, initial={"AutoCurveSpeedFactor": "130"})
  written = apply_global_defaults(params)
  assert "AutoCurveSpeedFactor" not in written
  assert params.get("AutoCurveSpeedFactor") == "130"
  assert params.get("DisableDM") == "1"
  assert params.get("DriverMonitoringEnabled") == "0"
  assert params.get("ShowPathMode") == "16"

  apply_global_defaults(params, force=True)
  assert params.get("AutoCurveSpeedFactor") == "150"


def test_hyundai_gets_nnff_only_while_other_brands_keep_nnff_off(tmp_path):
  all_keys = set(CAR_PROFILE_DEFAULTS["HYUNDAI_SANTA_FE"]) | set(BRAND_DEFAULTS["HYUNDAI"])
  stock = {k: "0" for k in all_keys}
  stock["CarSelected3"] = "MOCK"

  # Toyota: no brand/car profile applied, NNFF stays 0
  toyota = FakeParams(stock, initial={**stock, "CarSelected3": "Toyota RAV4 2022"})
  assert detect_car_profile(toyota) is None
  profile, written = apply_car_profile_defaults(toyota, marker_path=tmp_path / "toyota.json")
  assert profile is None and written == []
  assert toyota.get("NNFF") == "0"
  assert toyota.get("LateralTorqueCustom") == "0"

  # Non-Santa-Fe Hyundai (e.g. Elantra): gets NNFF=1, never Santa Fe torque/radar params
  elantra = FakeParams(stock, initial={**stock, "CarSelected3": "Hyundai Elantra 2021-23"})
  assert detect_car_profile(elantra) == "HYUNDAI"
  profile, written = apply_car_profile_defaults(elantra, marker_path=tmp_path / "elantra.json")
  assert profile == "HYUNDAI"
  assert written == ["NNFF"]
  assert elantra.get("NNFF") == "1"
  assert elantra.get("LateralTorqueCustom") == "0"
  assert elantra.get("EnableRadarTracks") == "0"

  # Honda (e.g. Accord): gets NNFF=1 + SpeedFromPCM=3, never Santa Fe torque/radar params
  honda_stock = {**stock, "SpeedFromPCM": "2"}
  accord = FakeParams(honda_stock, initial={**honda_stock, "CarSelected3": "Honda Accord 2018-22"})
  assert detect_car_profile(accord) == "HONDA"
  profile, written = apply_car_profile_defaults(accord, marker_path=tmp_path / "accord.json")
  assert profile == "HONDA"
  assert sorted(written) == ["NNFF", "SpeedFromPCM"]
  assert accord.get("NNFF") == "1"
  assert accord.get("SpeedFromPCM") == "3"
  assert accord.get("LateralTorqueCustom") == "0"
  assert accord.get("EnableRadarTracks") == "0"


def test_santa_fe_profile_applies_once_and_respects_user_overrides(tmp_path):
  stock = {k: "100" for k in CAR_PROFILE_DEFAULTS["HYUNDAI_SANTA_FE"]}
  stock["CarSelected3"] = "MOCK"
  marker = tmp_path / ".custom_car_profiles.json"

  sf = FakeParams(stock, initial={**stock, "CarSelected3": "Hyundai Santa Fe 2019-20", "LateralTorqueKpV": "80"})
  profile, written = apply_car_profile_defaults(sf, marker_path=marker)
  assert profile == "HYUNDAI_SANTA_FE"
  assert "LateralTorqueKpV" not in written
  assert sf.get("LateralTorqueKpV") == "80"
  assert sf.get("LateralTorqueAccelFactor") == "3100"
  assert sf.get("EnableCornerRadar") == "2"
  assert sf.get("NNFF") == "1"

  # Subsequent boots never re-override a user changing a knob back to stock default
  sf.put_int("LateralTorqueAccelFactor", 100)
  profile2, written2 = apply_car_profile_defaults(sf, marker_path=marker)
  assert profile2 == "HYUNDAI_SANTA_FE" and written2 == []
  assert sf.get("LateralTorqueAccelFactor") == "100"

  # Explicit reset (force=True) restores the full Santa Fe profile
  apply_car_profile_defaults(sf, force=True, marker_path=marker)
  assert sf.get("LateralTorqueKpV") == "72"
  assert sf.get("LateralTorqueAccelFactor") == "3100"


def test_fingerprint_carname_and_vin_hash_matching():
  assert detect_car_profile(FakeParams({}, initial={"CarName": "HYUNDAI_SANTA_FE"})) == "HYUNDAI_SANTA_FE"
  assert detect_car_profile(FakeParams({}, initial={"CarName": "HYUNDAI_ELANTRA_2021"})) == "HYUNDAI"
  assert detect_car_profile(FakeParams({}, initial={"CarName": "TOYOTA_RAV4"})) is None
  assert "c1c0605291078b71" in CAR_PROFILE_VIN_HASHES
  assert _match_vin("") is None
  assert _match_vin("OTHER_VIN_1234567") is None
