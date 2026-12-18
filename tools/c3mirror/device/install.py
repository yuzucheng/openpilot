"""Version-checked UI integration with reversible, conflict-safe local edits."""
import hashlib
import os
import sys
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = Path('/data/openpilot/openpilot')
HASH = '604826bae1472ad79efa64d67975c27411a9a3e1ff5f612c520a595471ff0cca'
APP = 'system/ui/lib/application.py'
HOOK = 'system/ui/lib/c3mirror_hook.py'
EXTRA = ['selfdrive/ui/layouts/sidebar.py','selfdrive/ui/layouts/settings/settings.py','system/ui/widgets/list_view.py']


def patched(source):
  if hashlib.sha256(source).hexdigest()!=HASH:
    raise RuntimeError('Unknown application.py revision. No changes made.')
  text = source.decode()
  def swap(old,new):
    nonlocal text
    if text.count(old)!=1:
      raise ValueError(old)
    text = text.replace(old,new)
  swap('import atexit', '''import atexit
try:
  from openpilot.system.ui.lib.c3mirror_hook import mirror
except Exception:
  mirror = None''')
  swap('        self._mouse_events = self._mouse.get_events()', '''        self._mouse_events = self._mouse.get_events()
        if mirror is not None:
          mirror.tick(self, self._mouse_events)''')
  swap('not (self._record_enabled or RECORD or BURN_IN_MODE', 'not ((mirror is not None and mirror.rendering) or self._record_enabled or RECORD or BURN_IN_MODE')
  swap('        rl.end_drawing()', '''        if mirror is not None and getattr(mirror, "prompt", None):
          mirror.draw_prompt(self, rl)
        rl.end_drawing()
        if mirror is not None and (mirror.rendering or mirror.target):
          mirror.capture(render_texture, rl)''')
  swap('  def set_should_render(self, should_render: bool):','''  def pointer_position(self):
    if mirror is not None and mirror.down:
      p = self._last_mouse_event.pos
      return rl.Vector2(p.x, p.y)
    return rl.get_mouse_position()

  def pointer_down(self):
    return (mirror is not None and mirror.down) or rl.is_mouse_button_down(rl.MouseButton.MOUSE_BUTTON_LEFT)

  def set_should_render(self, should_render: bool):''')
  return text.encode()


def changes(base):
  edits = {APP:patched((base/APP).read_bytes()),HOOK:(HERE/'c3mirror_hook.py').read_bytes()}
  if (base/HOOK).exists():
    raise RuntimeError('Hook already present')
  for name in EXTRA:
    source = (base/name).read_text()
    if 'import gui_app' not in source or 'rl.get_mouse_position()' not in source:
      raise RuntimeError('Incompatible widget: '+name)
    edits[name] = source.replace('rl.get_mouse_position()','gui_app.pointer_position()').replace(
      'rl.is_mouse_button_down(rl.MouseButton.MOUSE_BUTTON_LEFT)','gui_app.pointer_down()').encode()
  for name,value in edits.items():
    compile(value,name,'exec')
  return edits


def write(path,data):
  temp = path.with_suffix('.c3mirror-new')
  with temp.open('xb') as f:
    f.write(data)
  temp.chmod(0o644)
  os.replace(temp,path)


def install(base,backup):
  edits = changes(base)
  backup.mkdir(mode=0o700)
  for name,value in edits.items():
    for kind in ('before','after'):
      path = backup/kind/name
      path.parent.mkdir(parents=True,exist_ok=True)
      if kind=='after':
        path.write_bytes(value)
      elif name!=HOOK:
        shutil.copy2(base/name,path)
  try:
    for name in (HOOK,APP,*EXTRA):
      write(base/name,edits[name])
  except BaseException:
    restore(base,backup)
    raise


def restore(base,backup):
  for name in (*EXTRA,APP,HOOK):
    path = base/name
    if name==HOOK and not path.exists():
      continue
    if path.read_bytes()!=(backup/'after'/name).read_bytes():
      if name!=HOOK and path.read_bytes()==(backup/'before'/name).read_bytes():
        continue
      raise RuntimeError('Preserved newer local changes: '+name)
  for name in (*EXTRA,APP):
    write(base/name,(backup/'before'/name).read_bytes())
  (base/HOOK).unlink(missing_ok=True)
  backup.rename(backup.with_name('restored-'+str(os.getpid())))


if __name__=='__main__':
  action = sys.argv[1]
  if action=='check':
    changes(BASE)
    print('Compatible UI')
  elif action in ('install','restore'):
    if Path('/data/params/d/IsOffroad').read_text().strip()!='1' or Path('/data/params/d/IsOnroad').read_text().strip()!='0':
      raise SystemExit('Park and power down the ignition first')
    (install if action=='install' else restore)(BASE,HERE/'backup')
    print('Ready for next normal openpilot startup')
  else:
    raise SystemExit('check | install | restore')
