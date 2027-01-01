from types import SimpleNamespace as NS

from openpilot.selfdrive.carrot.carrot_navi_control import parse_carrot_navi_control


def test_parse_carrot_navi_control_exposes_lane_count():
  data = {
    "schemaVersion": 1,
    "connected": True,
    "sessionId": "sim-1",
    "navigationStatus": {"meta": {"present": True, "sequence": 1}, "guidanceActive": True, "offRoute": False},
    "vehicle": {"meta": {"present": False, "sequence": 0}},
    "speed": {"meta": {"present": False, "sequence": 0}},
    "guidanceCurrent": {"meta": {"present": True, "sequence": 1}, "distanceM": 300, "turnType": 6},
    "guidanceNext": {"meta": {"present": False, "sequence": 0}},
    "route": {"meta": {"present": False, "sequence": 0}},
    "trafficSignal": {"meta": {"present": False, "sequence": 0}},
    "laneCurrent": {"meta": {"present": True, "sequence": 2}, "count": 4, "roadCategory": 1, "roadCategoryValid": True},
  }
  ctrl = parse_carrot_navi_control(data)
  assert ctrl is not None
  assert ctrl.lane_count == 4
  assert ctrl.road_category == 1
  assert ctrl.current.turn_type == 6
