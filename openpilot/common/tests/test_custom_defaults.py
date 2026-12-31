from openpilot.common.custom_defaults import (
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


def test_global_defaults_empty_so_other_cars_keep_stock_defaults():
  assert GLOBAL_DEFAULTS == {}
  stock = {"UseLaneLineSpeed": "0", "AutoCurveSpeedFactor": "120", "NNFF": "0"}
  params = FakeParams(stock, initial=dict(stock))
  assert apply_global_defaults(params) == []
  assert apply_global_defaults(params, force=True) == []
  assert params.get("AutoCurveSpeedFactor") == "120"
  assert params.get("NNFF") == "0"


def test_santa_fe_profile_applies_once_and_ignores_other_cars(tmp_path):
  stock = {k: "100" for k in CAR_PROFILE_DEFAULTS["HYUNDAI_SANTA_FE"]}
  stock["CarSelected3"] = "MOCK"
  marker = tmp_path / ".custom_car_profiles.json"

  # Other vehicle must keep stock defaults and never receive Santa Fe profile
  other = FakeParams(stock, initial={**stock, "CarSelected3": "Toyota RAV4 2022"})
  assert detect_car_profile(other) is None
  profile, written = apply_car_profile_defaults(other, marker_path=marker)
  assert profile is None and written == []
  assert other.get("LateralTorqueKpV") == "100"
  assert other.get("AutoCurveSpeedFactor") == "100"

  # Santa Fe preserves one already-customized param and fills the rest (incl. UseLaneLineSpeed=0)
  sf = FakeParams(stock, initial={**stock, "CarSelected3": "Hyundai Santa Fe 2019-20", "LateralTorqueKpV": "80"})
  profile, written = apply_car_profile_defaults(sf, marker_path=marker)
  assert profile == "HYUNDAI_SANTA_FE"
  assert "LateralTorqueKpV" not in written
  assert sf.get("LateralTorqueKpV") == "80"
  assert sf.get("LateralTorqueAccelFactor") == "3100"
  assert sf.get("UseLaneLineSpeed") == "0"
  assert sf.get("ShowPathMode") == "16"
  assert sf.get("CruiseMaxVals3") == "75"

  # Subsequent boots never re-override a user changing a knob back to stock default
  sf.put_int("LateralTorqueAccelFactor", 100)
  profile2, written2 = apply_car_profile_defaults(sf, marker_path=marker)
  assert profile2 == "HYUNDAI_SANTA_FE" and written2 == []
  assert sf.get("LateralTorqueAccelFactor") == "100"

  # Explicit reset (force=True) restores the full Santa Fe profile
  apply_car_profile_defaults(sf, force=True, marker_path=marker)
  assert sf.get("LateralTorqueKpV") == "72"
  assert sf.get("LateralTorqueAccelFactor") == "3100"
  assert sf.get("UseLaneLineSpeed") == "0"


def test_fingerprint_carname_and_vin_hash_matching():
  assert detect_car_profile(FakeParams({}, initial={"CarName": "HYUNDAI_SANTA_FE"})) == "HYUNDAI_SANTA_FE"
  assert detect_car_profile(FakeParams({}, initial={"CarName": "TOYOTA_RAV4"})) is None
  assert "c1c0605291078b71" in CAR_PROFILE_VIN_HASHES
  assert _match_vin("") is None
  assert _match_vin("OTHER_VIN_1234567") is None
