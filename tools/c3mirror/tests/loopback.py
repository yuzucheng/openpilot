"""End-to-end Android gesture fixture, no openpilot imports or access to real input."""
from pathlib import Path
import collections
import os
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as Obj

sys.path.insert(0,str(Path(__file__).resolve().parent))
import c3mirror_hook as hook
import server

# Private socket and synthetic frames. All gestures terminate at a fake app.
tmp=tempfile.TemporaryDirectory()
server.ROOT=hook.ROOT=Path(tmp.name)
server.DIRECT=False
server.INPUT=True
server.TEST=False
server.Screen.frame_original=server.Screen.frame

def bench(self):
  import numpy as np
  import cv2
  now=time.monotonic()
  if now-self.last<.1: return
  self.last=now
  img=np.full((512,1024,4),(14,35,52,255),np.uint8)
  cv2.putText(img,'TOUCH TEST   /   OFFLINE',(55,95),0,1.4,(44,221,170,255),3)
  for x,y in points.copy():
    cv2.circle(img,(int(x*1024/2160),int(y*512/1080)),8,(80,240,180,255),-1)
  return img,10

points=[]
server.Screen.frame=bench
class Bus(dict): pass
sm=Bus(pandaStates=[Obj(ignitionLine=False,ignitionCan=False,pandaType='test')],deviceState=Obj(started=False,thermalStatus=0))
sm.alive=sm.valid=dict.fromkeys(sm,True)
state=Obj(sm=sm,started=False,ignition=False)
sys.modules['openpilot.selfdrive.ui.ui_state']=Obj(ui_state=state)
sys.modules['openpilot.system.ui.lib.application']=Obj(
 MouseEvent=collections.namedtuple('MouseEvent','pos slot left_pressed left_released left_down t'),
 MousePos=collections.namedtuple('MousePos','x y'))
app=Obj(width=2160,height=1080,_should_render=True,_ensure_render_texture_for_recording=lambda:None)
def fake_ui():
  h=hook.Hook()
  while True:
    time.sleep(.05)
    if not hasattr(server,'buf'):continue
    now=time.monotonic()
    sm.recv_time=dict.fromkeys(sm,now)
    hook.HEADER.pack_into(server.buf,0,2,now,1024,512,10)
    events=[]
    h.tick(app,events)
    for e in events:
      print('DOWN' if e.left_pressed else 'UP' if e.left_released else 'MOVE',int(e.pos.x),int(e.pos.y),flush=True)
      points.append(e.pos)
    del points[:-120]

threading.Thread(target=fake_ui,daemon=True).start()
server.main()
