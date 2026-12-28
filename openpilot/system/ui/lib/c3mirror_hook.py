"""Raylib adapter. No network or encoder work on the UI thread."""
import mmap
import os
import socket
import struct
import time
from pathlib import Path

ROOT = Path('/dev/shm/c3mirror')
SIZES = ((1024,512,20),(1280,640,20),(1920,960,20))
HEADER = struct.Struct('<QdIII')
CAPACITY = 64 + 1920*960*4


def isolated_hil():
  return (os.getenv("SIMULATION") == "1" and os.getenv("OPENPILOT_PREFIX") == "opsim"
          and os.getenv("PARAMS_ROOT") == "/dev/shm/opsim-params-owned"
          and os.getenv("OPSIM_RUN") == "/data/opsim-hil/run"
          and os.getenv("NOBOARD") == "1"
          and {"pandad", "camerad"} <= set(os.getenv("BLOCK", "").split(",")))


def parked(state, now):
  try:
    sm = state.sm
    pandas = sm['pandaStates']
    if isolated_hil():
      cs = sm['carState']
      return bool(all(sm.valid[k] and sm.alive[k] and 0 <= now-sm.recv_time[k] < limit
                      for k,limit in (('carState',.4),('selfdriveState',.4),('deviceState',1.5)))
                  and cs.canValid and str(cs.gearShifter)=='park' and cs.standstill
                  and abs(cs.vEgo) < .01 and not sm['selfdriveState'].enabled
                  and not sm['selfdriveState'].active)
    return bool(not os.getenv('SIMULATION') and not os.getenv('OPENPILOT_PREFIX') and not state.started and not state.ignition and not sm['deviceState'].started
                and all(sm.valid[k] and sm.alive[k] and 0 <= now-sm.recv_time[k] < 1.5
                        for k in ('pandaStates','deviceState'))
                and pandas and all(str(p.pandaType) != 'unknown' and not p.ignitionLine
                                   and not p.ignitionCan for p in pandas))
  except Exception:
    return False


def access(state, now):
  if parked(state,now):
    return 1
  try:
    sm = state.sm
    if not state.started or not sm['deviceState'].started or not sm['carState'].canValid:
      return 0
    if not all(sm.valid[k] and sm.alive[k] and 0 <= now-sm.recv_time[k] < limit
               for k,limit in (('carState',.4),('selfdriveState',.4),('deviceState',1.5))):
      return 0
    if isolated_hil():
      return 1
    if os.getenv('SIMULATION') or os.getenv('OPENPILOT_PREFIX'):
      return 0
    return 2
  except Exception:
    return 0


def browse(app,x,y):
  # Route taps only to navigation methods, never to controls or dialogs.
  from openpilot.selfdrive.ui.layouts.main import MainLayout, MainState
  from openpilot.selfdrive.ui.layouts.sidebar import SETTINGS_BTN
  from openpilot.selfdrive.ui.ui_state import device
  layout=app._nav_stack[-1]
  if not isinstance(layout,MainLayout):
    return
  def inside(r):
    return r.x<=x<r.x+r.width and r.y<=y<r.y+r.height
  if layout._current_mode==MainState.ONROAD:
    if layout._sidebar.is_visible and inside(SETTINGS_BTN):
      layout._on_settings_clicked()
    elif 550<x<1650 and 200<y<860:
      layout._on_onroad_clicked()
  elif layout._current_mode==MainState.SETTINGS and x<500:
    settings=layout._layouts[MainState.SETTINGS]
    if inside(settings._close_btn_rect):
      layout._set_mode_for_state()
    else:
      for kind,panel in settings._panels.items():
        if inside(panel.button_rect):
          settings.set_current_panel(kind)
          break
  device._reset_interactive_timeout()


def _apply_panel_off(off: bool):
  try:
    from openpilot.system.hardware import HARDWARE
    if off:
      HARDWARE.set_screen_brightness(0)
      HARDWARE.set_display_power(False)
    else:
      HARDWARE.set_display_power(True)
  except Exception:
    pass
  if not off:
    try:
      from openpilot.selfdrive.ui.ui_state import device
      device._last_brightness = -1
    except Exception:
      pass


class Hook:
  def __init__(self):
    self.buffer = self.sock = self.target = None
    self.rendering = self.active = self.down = self.allowed = False
    self.screen_off = False
    self.local = set()
    self.prompt = None
    self.choice = self.nav_press = None
    self.last_wake = 0
    self.last = self.next_frame = self.retry = self.hold = self.pause = 0
    self.seq = self.mode = self.slow = 0

  def _sync_screen_off(self, want_off: bool):
    if want_off:
      if not self.screen_off:
        self.screen_off = True
        _apply_panel_off(True)
      try:
        from openpilot.selfdrive.ui.ui_state import device
        if getattr(device, '_last_brightness', 0) != 0:
          device._last_brightness = 0
          _apply_panel_off(True)
      except Exception:
        pass
    elif self.screen_off:
      self.screen_off = False
      _apply_panel_off(False)

  def draw_prompt(self,app,rl):
    try:
      font=app.font()
      rl.draw_rectangle(390,310,1380,460,rl.Color(12,28,38,255))
      def label(text,x,y,size):
        rl.draw_text_ex(font,text,rl.Vector2(x,y),size,1,rl.WHITE)
      label("C3 Mirror   "+self.prompt,490,355,58)
      label("允许此设备投屏并操作屏幕？",490,446,52)
      for x,c,t in [(490,rl.Color(75,85,99,255),"拒绝"),(1130,rl.Color(0,121,100,255),"允许")]:
        rl.draw_rectangle(x,570,540,138,c)
        label(t,x+207,607,56)
    except Exception:
      self.prompt=None

  def ask_local(self,events):
    if not self.prompt:
      self.choice=None
      self.prompt=socket.inet_ntoa(self.buffer[55:59])
      events.clear()
      return
    for e in events:
      x,y=e.pos.x,e.pos.y
      button=(2 if 1130<=x<1670 else 3 if 490<=x<1030 else None) if 570<=y<708 else None
      if e.left_pressed:
        self.choice=button
      if e.left_released:
        if button and button==self.choice:
          self.buffer[54]=button
          self.prompt=None
          break
        self.choice=None
    events.clear()

  def disconnect(self):
    self._sync_screen_off(False)
    self.prompt=self.choice=self.nav_press=None
    self.rendering = self.active = self.allowed = False
    if self.sock:
      self.sock.close()
      self.sock = None
    if self.buffer is not None:
      self.buffer.close()
      self.buffer = None
    self.retry = time.monotonic()+1

  def connect(self):
    if ROOT.is_symlink() or ROOT.stat().st_uid != os.getuid() or ROOT.stat().st_mode & 0o077:
      raise PermissionError()
    with (ROOT/'frames').open('r+b') as f:
      self.buffer = mmap.mmap(f.fileno(), CAPACITY)
    self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    self.sock.setblocking(False)
    (ROOT/'input').unlink(missing_ok=True)
    self.sock.bind(str(ROOT/'input'))

  def tick(self, app, events):
    from openpilot.system.ui.lib.application import MouseEvent, MousePos
    now = time.monotonic()
    def cancel():
      if self.down:
        events.insert(0, MouseEvent(MousePos(-100,-100),0,False,True,False,now))
        self.down = False
    for e in events:
      if e.left_down:
        self.local.add(e.slot)
      else:
        self.local.discard(e.slot)
      self.hold = now + .5
    if self.local and now > self.hold + 2.0:
      self.local.clear()
    try:
      if self.buffer is None:
        if now < self.retry or now < self.pause:
          return
        self.connect()
      heartbeat, mode, control = struct.unpack_from('<dII', self.buffer, 32)
      if heartbeat <= 0 or not 0 <= now-heartbeat < 1.0 or mode >= len(SIZES):
        cancel()
        self.disconnect()
        return
      from openpilot.selfdrive.ui.ui_state import ui_state
      status = ui_state.sm['deviceState'].thermalStatus
      thermal = int(getattr(status, 'raw', status))
      self.mode = 0 if thermal >= 1 or self.slow >= 3 else mode
      self.active = bool(app._should_render and thermal < 2 and now >= self.pause)
      policy=access(ui_state,now)
      if self.buffer[54]==1:
        if not parked(ui_state,now) or thermal>=2:
          self.buffer[54]=3
          self.prompt=None
        elif self.active:
          self.ask_local(events)
      else:
        self.prompt=None
      # Physical touch on C3 immediately wakes screen from mirror screen-off.
      if self.local and self.buffer[60]==1:
        self.buffer[60]=0
      want_off = bool(self.buffer[60]==1 and not self.prompt and self.buffer[54]!=1)
      self._sync_screen_off(want_off)
      if (control or want_off or self.buffer[54]==1) and not ui_state.started and thermal<2 and now-self.last_wake>5:
        from openpilot.selfdrive.ui.ui_state import device
        device._reset_interactive_timeout()
        self.last_wake=now
      permitted=bool(control and self.active and not self.local and now>=self.hold and not self.prompt)
      self.allowed=permitted and policy==1
      menu=permitted and policy==2
      self.buffer[52]=policy if permitted else 0
      if not menu:
        self.nav_press=None
      if not self.allowed or now-self.last > .55:
        cancel()
      for _ in range(32):
        try:
          data = self.sock.recv(128)
        except BlockingIOError:
          break
        if len(data) != 17:
          continue
        stamp, kind, x, y = struct.unpack('<dBff', data)
        if not 0 <= time.monotonic()-stamp <= .25:
          continue
        if menu:
          if kind==0:
            self.nav_press=(x,y,now)
          elif kind in (2,3):
            if self.nav_press and kind==2:
              px,py,ts=self.nav_press
              if now-ts<.8 and abs(px-x)<.025 and abs(py-y)<.04:
                browse(app,x*app.width,y*app.height)
            self.nav_press=None
          continue
        if not self.allowed:
          continue
        if kind == 3 or not (0 <= x < 1 and 0 <= y < 1):
          cancel()
        elif (kind == 0 and not self.down) or (kind in (1,2) and self.down):
          self.down = kind != 2
          self.last = now
          events.append(MouseEvent(MousePos(x*app.width,y*app.height),0,kind==0,kind==2,self.down,now))
      self.rendering = self.active and self.buffer[53] == 1
      if self.rendering:
        app._ensure_render_texture_for_recording()
    except Exception:
      cancel()
      self.disconnect()

  def capture(self, texture, rl):
    now = time.monotonic()
    try:
      if not self.rendering:
        if self.target:
          rl.unload_render_texture(self.target)
          self.target = None
        return
      if not texture or now < self.next_frame:
        return
      w,h,fps = SIZES[self.mode]
      self.next_frame = now + .92/fps
      if not self.target or self.target.texture.width != w:
        if self.target:
          rl.unload_render_texture(self.target)
        self.target = rl.load_render_texture(w,h)
        if not self.target.id:
          raise RuntimeError('no framebuffer')
      rl.begin_texture_mode(self.target)
      try:
        src = texture.texture
        # Positive source height cancels the bottom-up GL readback.
        rl.draw_texture_pro(src,rl.Rectangle(0,0,src.width,src.height),rl.Rectangle(0,0,w,h),
                            rl.Vector2(0,0),0,rl.WHITE)
      finally:
        rl.end_texture_mode()
      img = rl.load_image_from_texture(self.target.texture)
      try:
        if img.data == rl.ffi.NULL or img.width != w or img.height != h or img.format != 7:
          raise ValueError('invalid RGBA')
        self.seq += 2
        struct.pack_into('<Q',self.buffer,0,self.seq-1)
        self.buffer[64:64+w*h*4] = rl.ffi.buffer(img.data,w*h*4)
        HEADER.pack_into(self.buffer,0,self.seq-1,now,w,h,fps)
        struct.pack_into('<Q',self.buffer,0,self.seq)
      finally:
        rl.unload_image(img)
      elapsed = time.monotonic()-now
      self.slow = max(0,self.slow+(1 if elapsed>.018 else -1))
      if elapsed>.09 or self.slow>=7:
        self.pause = now+15
        self.slow = 0
    except Exception:
      self.disconnect()

mirror = Hook()
