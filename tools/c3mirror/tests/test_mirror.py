import collections
import os
import shutil
import socket
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'device'))
import c3mirror_hook as hook
import install

MouseEvent = collections.namedtuple('MouseEvent','pos slot left_pressed left_released left_down t')
MousePos = collections.namedtuple('MousePos','x y')


class Messages(dict):
  def __init__(self):
    super().__init__(pandaStates=[Obj(pandaType='redPanda',ignitionLine=False,ignitionCan=False)],
                     deviceState=Obj(started=False,thermalStatus=Obj(raw=0)))
    self.alive = self.valid = dict.fromkeys(self,True)
    self.recv_time = dict.fromkeys(self,time.monotonic())


class InputTests(unittest.TestCase):
  def setUp(self):
    tmp = tempfile.TemporaryDirectory(dir='/tmp')
    self.addCleanup(tmp.cleanup)
    self.root = Path(tmp.name)
    with (self.root/'frames').open('wb') as f:
      f.truncate(hook.CAPACITY)
      f.seek(32)
      f.write(struct.pack('<dII',time.monotonic(),1,1))
    self.state = Obj(sm=Messages(),started=False,ignition=False)
    for ctx in [patch.object(hook,'ROOT',self.root),
                patch.dict(os.environ,SIMULATION='',OPENPILOT_PREFIX=''),
                patch.dict(sys.modules,{'openpilot.system.ui.lib.application':Obj(MouseEvent=MouseEvent,MousePos=MousePos),
                                        'openpilot.selfdrive.ui.ui_state':Obj(ui_state=self.state,device=Obj(_reset_interactive_timeout=lambda:None))})]:
      ctx.start()
      self.addCleanup(ctx.stop)
    self.h = hook.Hook()
    self.addCleanup(self.h.disconnect)
    self.sock = socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM)
    self.addCleanup(self.sock.close)
    self.app = Obj(width=2160,height=1080,_should_render=True)
    self.tick()
    self.assertTrue(self.h.allowed)

  def tick(self,*local):
    events = list(local)
    self.h.tick(self.app,events)
    return events

  def send(self,k,x=.5,y=.25,age=0):
    self.sock.sendto(struct.pack('<dBff',time.monotonic()-age,k,x,y),str(self.root/'input'))

  def test_tap_drag(self):
    for k in (0,1,2):
      self.send(k)
    events=self.tick()
    self.assertEqual([e.pos for e in events],[MousePos(1080,270)]*3)
    self.assertTrue(events[0].left_pressed and events[1].left_down and events[2].left_released)

  def test_local_preempts_remote(self):
    self.send(0)
    self.tick()
    result=self.tick(MouseEvent((1,1),0,True,False,True,time.monotonic()))
    self.assertTrue(result[0].left_released and result[0].pos.x<0)
    self.assertFalse(self.h.allowed)

  def test_timeout(self):
    self.send(0)
    self.tick()
    self.h.last -= 1
    self.assertLess(self.tick()[0].pos.x,0)

  def test_reject_stale_or_invalid(self):
    self.send(0,age=1)
    self.send(0,float('nan'))
    self.send(0,1.5)
    self.send(2)
    self.assertEqual(self.tick(),[])

  def test_ignition(self):
    self.send(0)
    self.tick()
    self.state.sm['pandaStates'][0].ignitionCan=True
    self.send(2)
    self.assertLess(self.tick()[0].pos.x,0)
    self.assertFalse(self.h.allowed)

  def test_gate(self):
    for change in (lambda s:setattr(s,'started',True),lambda s:setattr(s,'ignition',True),
                   lambda s:s.sm.recv_time.clear(), lambda s:s.sm['pandaStates'].clear(),
                   lambda s:s.sm.valid.clear(),lambda s:setattr(s.sm['deviceState'],'started',True)):
      s=Obj(sm=Messages(),started=False,ignition=False)
      change(s)
      self.assertFalse(hook.parked(s,time.monotonic()))
    with patch.dict(os.environ,SIMULATION='1'):
      self.assertFalse(hook.parked(self.state,time.monotonic()))

  def test_hil_parking_only(self):
    with patch.dict(os.environ,SIMULATION='1',OPENPILOT_PREFIX='opsim',
                    PARAMS_ROOT='/dev/shm/opsim-params-owned',OPSIM_RUN='/data/opsim-hil/run',
                    NOBOARD='1',BLOCK='pandad,camerad'):
      sm=self.state.sm
      sm.update(carState=Obj(gearShifter='park',standstill=True,canValid=True,vEgo=0),
                selfdriveState=Obj(enabled=False,active=False))
      sm.valid=sm.alive=dict.fromkeys(sm,True)
      sm.recv_time=dict.fromkeys(sm,time.monotonic())
      self.assertTrue(hook.parked(self.state,time.monotonic()))
      for name,value in [('NOBOARD','0'),('PARAMS_ROOT','/data/params'),('BLOCK','camerad')]:
        with patch.dict(os.environ,{name:value}):
          self.assertFalse(hook.parked(self.state,time.monotonic()))
      for obj,k,v in [(sm['carState'],'gearShifter','drive'),(sm['carState'],'vEgo',1),
                      (sm['selfdriveState'],'active',True),(sm['carState'],'canValid',False)]:
        old=getattr(obj,k)
        setattr(obj,k,v)
        self.assertFalse(hook.parked(self.state,time.monotonic()))
        setattr(obj,k,old)
      sm.recv_time['carState']-=1
      self.assertFalse(hook.parked(self.state,time.monotonic()))

  def test_driving_policy(self):
    sm=self.state.sm
    self.state.started=self.state.ignition=sm['deviceState'].started=True
    sm.update(carState=Obj(gearShifter='drive',standstill=False,canValid=True,vEgo=22),
              selfdriveState=Obj(enabled=True,active=True))
    sm.valid=sm.alive=dict.fromkeys(sm,True)
    sm.recv_time=dict.fromkeys(sm,time.monotonic())
    self.assertEqual(hook.access(self.state,time.monotonic()),2)
    self.send(0)
    self.assertEqual(self.tick(),[])
    with patch.dict(os.environ,SIMULATION='1',OPENPILOT_PREFIX='opsim',
                    PARAMS_ROOT='/dev/shm/opsim-params-owned',OPSIM_RUN='/data/opsim-hil/run',
                    NOBOARD='1',BLOCK='pandad,camerad'):
      self.assertEqual(hook.access(self.state,time.monotonic()),1)
      sm.recv_time['carState']-=1
      self.assertEqual(hook.access(self.state,time.monotonic()),0)

  def test_pair_local_only(self):
    self.h.buffer[54]=1
    self.tick()
    self.send(0,.65,.60)
    self.send(2,.65,.60)
    self.assertEqual(self.tick(),[])
    self.assertEqual(self.h.buffer[54],1)
    self.tick(MouseEvent(MousePos(1400,650),0,True,False,True,time.monotonic()),
              MouseEvent(MousePos(1400,650),0,False,True,False,time.monotonic()))
    self.assertEqual(self.h.buffer[54],2)

  def test_heartbeat(self):
    self.send(0)
    self.tick()
    struct.pack_into('<d',self.h.buffer,32,0)
    self.assertLess(self.tick()[0].pos.y,0)
    self.assertFalse(self.h.active)

  def test_screen_off_and_wake(self):
    calls=[]
    with patch.object(hook,'_apply_panel_off',side_effect=calls.append):
      self.h.buffer[60]=1
      self.tick()
      self.assertTrue(self.h.screen_off)
      self.assertEqual(calls,[True])
      # Physical touch on C3 immediately clears screen-off and wakes display.
      self.tick(MouseEvent(MousePos(500,500),0,True,False,True,time.monotonic()))
      self.assertEqual(self.h.buffer[60],0)
      self.assertFalse(self.h.screen_off)
      self.assertEqual(calls,[True,False])
      # Re-enable screen-off, then verify pairing prompt forces screen ON.
      self.tick(MouseEvent(MousePos(500,500),0,False,True,False,time.monotonic()))
      self.h.buffer[60]=1
      self.tick()
      self.assertTrue(self.h.screen_off)
      self.h.buffer[54]=1
      self.tick()
      self.assertFalse(self.h.screen_off)
      # Disconnect always restores display power.
      self.h.buffer[54]=0
      self.tick()
      self.assertTrue(self.h.screen_off)
      self.h.disconnect()
      self.assertFalse(self.h.screen_off)

  def test_install_and_rollback(self):
    if not os.environ.get('OPENPILOT_ROOT'):
      self.skipTest('Set OPENPILOT_ROOT to an unpatched compatible checkout')
    src=Path(os.environ['OPENPILOT_ROOT'])/'openpilot'
    work=self.root/'op'
    for f in (install.APP,*install.EXTRA):
      (work/f).parent.mkdir(parents=True,exist_ok=True)
      shutil.copyfile(src/f,work/f)
    backup=self.root/'backup'
    install.install(work,backup)
    self.assertIn('mirror.tick',(work/install.APP).read_text())
    install.restore(work,backup)
    for f in (install.APP,*install.EXTRA):
      self.assertEqual((work/f).read_bytes(),(src/f).read_bytes())
    self.assertFalse((work/install.HOOK).exists())

if __name__=='__main__':
  unittest.main()
