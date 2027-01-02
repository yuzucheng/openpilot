import ast
import math
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
import numpy as np

try:
  import capnp  # noqa: F401
except ModuleNotFoundError:
  _rt = ModuleType('openpilot.common.realtime')
  _rt.DT_MDL = 0.05
  _rt.DT_CTRL = 0.01
  sys.modules.setdefault('openpilot.common.realtime', _rt)

from openpilot.selfdrive.carrot.driving_mode import DrivingMode, get_mode_lead_response
from openpilot.selfdrive.carrot.lead_entry import CRAWL_LIMIT, MAX_ENTRY_BRAKE, LeadEntryPreview, entry_accel, preview_vehicle
from openpilot.selfdrive.controls.lib.queue_follow import QueueFollow
from openpilot.system.loggerd.boot_cleanup import clear_recording_locks


def _load_mpc_class():
  path = Path(__file__).resolve().parents[1] / "lib/longitudinal_mpc_lib/long_mpc.py"
  from openpilot.selfdrive.controls.lib.longitudinal_preview import LEAD_ACCEL_MIN_TRACK_FRAMES, LeadAccelResponseState, get_lead_accel_mpc_request
  from openpilot.selfdrive.controls.lib.longitudinal_cutout import cutout_obstacle_relief
  from openpilot.selfdrive.controls.lib.longitudinal_gap_recovery import LeadGapState, displayed_follow_distance
  from openpilot.selfdrive.controls.lib.longitudinal_braking_gap import LeadComfortState, braking_gap_reference, comfort_path_has_reserve
  from openpilot.selfdrive.carrot.radar_motion.lane_change_gap import LaneChangeGapPlan
  from openpilot.selfdrive.carrot.traffic_stop import get_traffic_stop_distance_adjust, get_traffic_stop_obstacle_distance

  class DummySolver:
    def reset(self): pass
    def set(self, *args): pass
    def cost_set(self, *args): pass
    def constraints_set(self, *args): pass
    def options_set(self, *args): pass

  ns = dict(
    np=np, math=math, struct=struct, os=os, time=None,
    log=SimpleNamespace(LongitudinalPersonality=SimpleNamespace(moreRelaxed=0, relaxed=1, standard=2, aggressive=3)),
    ACCEL_MIN=-3.5, DT_MDL=0.05, cloudlog=SimpleNamespace(error=lambda *a, **k: None),
    LEAD_ACCEL_TAU=1.5, LEAD_ACCEL_MIN_TRACK_FRAMES=LEAD_ACCEL_MIN_TRACK_FRAMES,
    LeadAccelResponseState=LeadAccelResponseState, get_lead_accel_mpc_request=get_lead_accel_mpc_request,
    cutout_obstacle_relief=cutout_obstacle_relief, LeadGapState=LeadGapState,
    displayed_follow_distance=displayed_follow_distance, LeadComfortState=LeadComfortState,
    braking_gap_reference=braking_gap_reference, comfort_path_has_reserve=comfort_path_has_reserve,
    LaneChangeGapPlan=LaneChangeGapPlan,
    get_traffic_stop_distance_adjust=get_traffic_stop_distance_adjust,
    get_traffic_stop_obstacle_distance=get_traffic_stop_obstacle_distance,
    AcadosOcpSolverCython=lambda *a, **k: DummySolver(),
    MODEL_NAME='long', SOURCES=['lead0', 'lead1', 'cruise', 'e2e'],
    X_DIM=3, U_DIM=1, PARAM_DIM=8, COST_E_DIM=5, COST_DIM=6, CONSTR_DIM=4,
    X_EGO_OBSTACLE_COST=5., X_EGO_COST=0., V_EGO_COST=0., A_EGO_COST=0.,
    A_CHANGE_COST=200., A_CHANGE_COST_STARTING=10., DANGER_ZONE_COST=100.,
    CRASH_DISTANCE=.25, LEAD_DANGER_FACTOR=0.8, LIMIT_COST=1e6,
    ACADOS_SOLVER_TYPE='SQP_RTI',
    N=12, COMFORT_BRAKE=2.5, STOP_DISTANCE=6.0,
    T_IDXS=np.array([10.0 * ((i / 12) ** 2) for i in range(13)]),
  )
  ns['T_DIFFS'] = np.diff(ns['T_IDXS'], prepend=[0.])
  ns['FCW_IDXS'] = ns['T_IDXS'] < 5.0
  ns['PRED_DANGER_IDXS'] = (ns['T_IDXS'] > 0.2) & (ns['T_IDXS'] < 3.0)
  ns['A_CHANGE_FACTORS'] = tuple(np.interp(t, [0., 1., 2.], [1., 1., 0.]) for t in ns['T_IDXS'][:12])
  tree = ast.parse(path.read_text(encoding='utf-8'))
  constants = [
    n for n in tree.body
    if isinstance(n, ast.Assign)
    and any(isinstance(t, ast.Name) and t.id in ('J_EGO_COST', 'MOVING_LEAD_DANGER_MAX') for t in n.targets)
  ]
  nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and not n.name.startswith('gen_')]
  exec(compile(ast.Module(body=constants + nodes, type_ignores=[]), str(path), 'exec'), ns)
  cls = ns['LongitudinalMpc']
  cls.run = lambda self: None
  return cls, ns['moving_lead_danger_factors']


class FakeSM(dict):
  def tick(self, now):
    self.alive = {k: True for k in self}
    self.valid = {k: True for k in self}
    self.recv_time = {k: now for k in self}
    self.logMonoTime = {k: round(now * 1e9) - 1_000_000 for k in self}


def _make_scene(v_ego=18.0, a_ego=0.8, d_rel=22.0, v_lead=14.0, a_lead=-1.5, desired_dist=28.0):
  cs = SimpleNamespace(
    canValid=True, gearShifter='drive', vEgo=v_ego, aEgo=a_ego,
    cruiseState=SimpleNamespace(available=True, standstill=False),
    gasPressed=False, brakePressed=False, standstill=False, brakeHoldActive=False,
    parkingBrake=False, softHoldActive=False, stockAeb=False, stockFcw=False,
    accFaulted=False, doorOpen=False, seatbeltUnlatched=False, carrotCruise=0,
    leftBlinker=False, rightBlinker=False, steeringPressed=False, buttonEvents=[],
    steeringAngleDeg=0.0, activateCruise=0,
  )
  lead = SimpleNamespace(
    status=True, radar=True, radarTrackId=12, modelProb=0.98,
    yRel=0.1, dRel=d_rel, vLead=v_lead, vRel=v_lead - v_ego, aLeadK=a_lead,
  )
  radar = SimpleNamespace(
    leadOne=lead,
    leadTwo=SimpleNamespace(status=False),
    leadCutInRisk=SimpleNamespace(status=False),
    leadsCutIn=[],
    radarErrors=SimpleNamespace(canError=False, radarFault=False, wrongConfig=False, radarUnavailableTemporary=False),
  )
  plan = SimpleNamespace(
    desiredDistance=desired_dist, longitudinalPlanSource='lead0', xState=0,
    signalAssistAction=0, signalObservationColor=0, shouldStop=False, fcw=False,
  )
  sm = FakeSM(radarState=radar, longitudinalPlan=plan, carControl=SimpleNamespace(latActive=True))
  return cs, sm


class TestC3LongBackports(unittest.TestCase):
  def test_boot_cleanup_clears_only_known_locks_once(self):
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp) / 'realdata'
      shm = Path(tmp) / 'shm'
      shm.mkdir()
      seg = root / '0000132d--28a64d65ef--3'
      seg.mkdir(parents=True)
      for name in ('rlog.lock', 'fcamera.hevc.lock', 'ecamera.hevc.lock', 'dcamera.hevc.lock', 'qcamera.ts.lock'):
        (seg / name).touch()
      (seg / 'other.lock').write_bytes(b'keep')
      (seg / 'fcamera.hevc').write_bytes(b'video')
      other_dir = root / 'boot'
      other_dir.mkdir()
      (other_dir / 'rlog.lock').touch()

      cleared1 = clear_recording_locks(str(root), str(shm))
      self.assertEqual(cleared1, 5)
      self.assertTrue((seg / 'other.lock').exists())
      self.assertTrue((seg / 'fcamera.hevc').exists())
      self.assertTrue((other_dir / 'rlog.lock').exists())

      # Manager restart must not run again while /dev/shm marker persists
      (seg / 'rlog.lock').touch()
      cleared2 = clear_recording_locks(str(root), str(shm))
      self.assertEqual(cleared2, 0)
      self.assertTrue((seg / 'rlog.lock').exists())

  def test_driving_mode_safe_caps_response_at_3(self):
    self.assertEqual(get_mode_lead_response(5, DrivingMode.Eco), 2)
    self.assertEqual(get_mode_lead_response(5, DrivingMode.Safe), 3)
    self.assertEqual(get_mode_lead_response(3, DrivingMode.Safe), 3)
    self.assertEqual(get_mode_lead_response(5, DrivingMode.Normal), 5)

  def test_lead_entry_moving_handover_and_guards(self):
    self.assertTrue(preview_vehicle(SimpleNamespace(openpilotLongitudinalControl=True)))
    self.assertFalse(preview_vehicle(SimpleNamespace(openpilotLongitudinalControl=False)))

    cs, sm = _make_scene()
    preview = LeadEntryPreview(controller=True)
    # Observe during gas override (inactive), should build track without commanding
    cs.gasPressed = True
    for i in range(4):
      now = 10.0 + i * 0.05
      sm.tick(now)
      out = preview.update(sm, cs, now, allowed=True, active=False)
      self.assertIsNone(out)

    # Release gas & engage -> should emit bounded negative preview accel during first 0.30s
    cs.gasPressed = False
    now = 10.20
    sm.tick(now)
    out = preview.update(sm, cs, now, allowed=True, active=True)
    self.assertIsNotNone(out)
    self.assertLess(out, 0.0)
    self.assertGreaterEqual(out, -MAX_ENTRY_BRAKE)

    # After 0.30s -> must expire cleanly
    now = 10.55
    sm.tick(now)
    self.assertIsNone(preview.update(sm, cs, now, allowed=True, active=True))

    # Guard: blinker or opening gap must return None
    cs2, sm2 = _make_scene()
    cs2.leftBlinker = True
    self.assertIsNone(entry_accel(cs2, sm2['radarState'], sm2['longitudinalPlan'], moving=True))

  def test_queue_follow_crawling_bounds(self):
    qf = QueueFollow()
    cs = SimpleNamespace(
      vEgo=1.4, aEgo=0.0, gasPressed=False, brakePressed=False, softHoldActive=False,
      brakeHoldActive=False, parkingBrake=False, canValid=True, standstill=False,
    )
    lead = SimpleNamespace(status=True, radar=True, radarTrackId=7, vLead=1.4, vRel=0.0, aLeadK=0.0, dRel=7.5)
    relief = 0.0
    for i in range(60):  # 3.0s at 20Hz
      relief = qf.update(cs, lead, 100.0 + i * 0.05, stop_distance=6.0, enabled=True, stopping=False)
    self.assertGreater(relief, 0.1)
    self.assertLessEqual(relief, 0.5)
    # Must zero immediately on stopping
    self.assertEqual(qf.update(cs, lead, 103.05, stop_distance=6.0, enabled=True, stopping=True), 0.0)

  def test_moving_lead_danger_factor_mpc_integration(self):
    mpc_cls, moving_fn = _load_mpc_class()
    # Direct function check
    f_open = moving_fn(np.array([25.0]), np.array([150.0]), v_rel=+1.0)
    self.assertAlmostEqual(float(f_open[0]), 0.80, places=6)
    f_close = moving_fn(np.array([25.0]), np.array([150.0]), v_rel=-2.0)
    self.assertGreater(float(f_close[0]), 0.85)
    self.assertLessEqual(float(f_close[0]), 0.90)

    # Full LongitudinalMpc.update check
    mpc = mpc_cls(mode='acc')
    mpc.set_cur_state(28.0, 0.0)
    mpc.set_accel_limits(-3.5, 1.8)
    lead = SimpleNamespace(status=True, radar=True, radarTrackId=5, dRel=35.0, vLead=22.0, vRel=-6.0, aLeadK=-1.0, aLeadTau=1.5, modelProb=0.99)
    absent = SimpleNamespace(status=False, radar=False, radarTrackId=-1, dRel=100.0, vLead=0.0, vRel=0.0, aLeadK=0.0, aLeadTau=1.5, modelProb=0.0)
    rs = SimpleNamespace(leadOne=lead, leadTwo=absent)
    carrot = SimpleNamespace(
      leadAccelResponse=1, myDrivingMode=3, jerk_factor=1.0, comfort_brake=2.5, stop_distance=6.0,
      mode='acc', v_cruise=30.0, stop_dist=1000.0, trafficStopDistanceAdjust=0.0, lane_change_active=False,
      dynamicTFollowLC=1.0, get_T_FOLLOW=lambda *a, **k: 1.45,
    )
    # Disabled -> stays 0.80
    mpc.update(carrot, False, rs, 30.0, *(np.zeros(13) for _ in range(4)),
               lead_track_frames=(10, 0), moving_lead_enabled=False)
    self.assertAlmostEqual(float(mpc.lead_danger_factor), 0.80, places=6)

    # Enabled & closing -> scales up into (0.80, 0.90]
    mpc.update(carrot, False, rs, 30.0, *(np.zeros(13) for _ in range(4)),
               lead_track_frames=(10, 0), moving_lead_enabled=True)
    self.assertGreater(float(mpc.lead_danger_factor), 0.85)
    self.assertLessEqual(float(mpc.lead_danger_factor), 0.90)

    # Opening gap -> returns to 0.80
    lead.vRel = +1.5
    mpc.update(carrot, False, rs, 30.0, *(np.zeros(13) for _ in range(4)),
               lead_track_frames=(10, 0), moving_lead_enabled=True)
    self.assertAlmostEqual(float(mpc.lead_danger_factor), 0.80, places=6)

    # Lane change active -> stays 0.80 even when closing
    lead.vRel = -5.0
    carrot.lane_change_active = True
    mpc.update(carrot, False, rs, 30.0, *(np.zeros(13) for _ in range(4)),
               lead_track_frames=(10, 0), moving_lead_enabled=True)
    self.assertAlmostEqual(float(mpc.lead_danger_factor), 0.80, places=6)


if __name__ == '__main__':
  unittest.main()
