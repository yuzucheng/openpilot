from openpilot.common.custom_defaults import (
  CAR_PROFILE_DEFAULTS,
  GLOBAL_DEFAULTS,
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


def test_global_defaults_only_fill_unset_unless_forced():
  stock = {k: "0" for k in GLOBAL_DEFAULTS}
  params = FakeParams(stock, initial={"NNFF": "0", "AutoCurveSpeedFactor": "135"})

  applied = apply_global_defaults(params)
  assert "NNFF" not in applied
  assert "AutoCurveSpeedFactor" not in applied
  assert params.get("NNFF") == "0"
  assert params.get("AutoCurveSpeedFactor") == "135"
  assert params.get("TurnSpeedControlMode") == "2"
  assert params.get("DriverMonitoringEnabled") == "0"

  apply_global_defaults(params, force=True)
  assert params.get("NNFF") == "1"
  assert params.get("AutoCurveSpeedFactor") == "150"


def test_santa_fe_profile_applies_once_and_ignores_other_cars(tmp_path):
  stock = {k: "100" for k in CAR_PROFILE_DEFAULTS["HYUNDAI_SANTA_FE"]}
  stock["CarSelected3"] = "MOCK"
  marker = tmp_path / ".custom_car_profiles.json"

  # Other vehicle must not receive Santa Fe tuning
  other = FakeParams(stock, initial={**stock, "CarSelected3": "Toyota RAV4 2022"})
  assert detect_car_profile(other) is None
  profile, written = apply_car_profile_defaults(other, marker_path=marker)
  assert profile is None and written == []
  assert other.get("LateralTorqueKpV") == "100"

  # Santa Fe with one already-customized param preserves that tweak and fills the rest
  sf = FakeParams(stock, initial={**stock, "CarSelected3": "Hyundai Santa Fe 2019-20", "LateralTorqueKpV": "80"})
  profile, written = apply_car_profile_defaults(sf, marker_path=marker)
  assert profile == "HYUNDAI_SANTA_FE"
  assert "LateralTorqueKpV" not in written
  assert sf.get("LateralTorqueKpV") == "80"
  assert sf.get("LateralTorqueAccelFactor") == "3100"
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
