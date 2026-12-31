"""C3 Remote Assist & One-Click Diagnostic Upload service.

Design & safety invariants:
- No password / manual SSH setup required for car owners.
- Remote SSH reverse tunnel ONLY starts when vehicle speed is 0 (offroad or vEgo <= 0.1 m/s).
- Background watchdog enforces vEgo == 0 (auto-stops if vEgo > 0.5 m/s) and 30-minute auto-timeout.
- Temporary support SSH public keys are tagged with `# c3assist-temp` in authorized_keys
  and removed automatically on stop/disconnect/timeout.
- Tunnel private key is fetched dynamically at runtime from the assist relay and never stored in git.
"""
from __future__ import annotations

import glob
import json
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


ASSIST_BASE_URL = os.environ.get("C3_ASSIST_URL", "https://carkeyai.cn/c3assist").rstrip("/")
TEMP_KEY_TAG = "# c3assist-temp"
DEFAULT_AUTHORIZED_KEYS = os.environ.get(
  "C3_ASSIST_AUTH_KEYS",
  "/tmp/authorized_keys",
)
TUNNEL_KEY_PATH = os.environ.get("C3_ASSIST_TUNNEL_KEY", "/tmp/c3assist_tunnel_key")
REPO_DIR = os.environ.get("C3_ASSIST_REPO_DIR", "/data/openpilot")
CRASH_DIR = os.environ.get("C3_ASSIST_CRASH_DIR", "/data/community/crashes")
TMUX_LOG_PATH = "/data/media/tmux.log"

MAX_SESSION_SECONDS = 1800  # 30 minutes
HEARTBEAT_INTERVAL_SECONDS = 25
WATCHDOG_POLL_SECONDS = 2.0
START_MAX_VEGO_MS = 0.1
STOP_MAX_VEGO_MS = 0.5
MAX_DIAG_BYTES = 200_000

_state_lock = threading.Lock()
_state: Dict[str, Any] = {
  "active": False,
  "proc": None,
  "port": None,
  "device_id": "",
  "console_url": f"{ASSIST_BASE_URL}/",
  "started_at": 0.0,
  "stop_event": None,
  "watchdog": None,
  "last_reason": "",
}


def _read_param_str(key: str, default: str = "") -> str:
  try:
    from openpilot.common.params import Params
    val = Params().get(key)
    if val is None:
      return default
    if isinstance(val, bytes):
      return val.decode("utf-8", errors="ignore").strip()
    return str(val).strip()
  except Exception:
    return default


def _read_param_bool(key: str, default: bool = False) -> bool:
  try:
    from openpilot.common.params import Params
    return bool(Params().get_bool(key))
  except Exception:
    return default


def _ensure_ssh_enabled() -> None:
  try:
    from openpilot.common.params import Params
    params = Params()
    if not params.get_bool("SshEnabled"):
      params.put_bool("SshEnabled", True)
  except Exception:
    pass


def _run_cmd(argv: List[str], cwd: Optional[str] = None, timeout: float = 5.0) -> str:
  try:
    proc = subprocess.run(
      argv,
      cwd=cwd,
      capture_output=True,
      text=True,
      timeout=timeout,
    )
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if out and err:
      return f"{out}\n{err}"
    return out or err
  except Exception as e:
    return f"<error: {e}>"


def get_device_metadata() -> Dict[str, str]:
  dongle_id = _read_param_str("DongleId") or _read_param_str("HardwareSerial") or socket.gethostname()
  car = _read_param_str("CarSelected3") or _read_param_str("CarName") or "unknown"
  git_cwd = REPO_DIR if os.path.isdir(REPO_DIR) else None
  branch = _run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=git_cwd) if git_cwd else ""
  commit = _run_cmd(["git", "rev-parse", "--short", "HEAD"], cwd=git_cwd) if git_cwd else ""
  if branch.startswith("<error:"):
    branch = ""
  if commit.startswith("<error:"):
    commit = ""
  return {
    "device_id": dongle_id,
    "car": car,
    "branch": branch,
    "commit": commit,
  }


def _import_messaging():
  try:
    from openpilot.cereal import messaging
    return messaging
  except Exception:
    import cereal.messaging as messaging
    return messaging


def _sample_vego() -> Optional[float]:
  """Poll carState briefly to read live vEgo (m/s). Returns None if unavailable."""
  try:
    messaging = _import_messaging()
    sm = messaging.SubMaster(["carState"])
    for _ in range(5):
      sm.update(150)
      if sm.updated["carState"] or sm.recv_frame.get("carState", 0) > 0:
        return abs(float(sm["carState"].vEgo))
  except Exception:
    return None
  return None


def is_vehicle_stationary() -> Tuple[bool, float, str]:
  """Return (is_stationary, v_ego_ms, source_reason).

  - Offroad (`IsOnroad == False`) is always considered stationary (0.0 m/s).
  - Onroad requires a fresh `carState` sample with `abs(vEgo) <= START_MAX_VEGO_MS`.
  """
  if not _read_param_bool("IsOnroad", default=False):
    return True, 0.0, "offroad"

  v_ego = _sample_vego()
  if v_ego is None:
    return False, -1.0, "onroad_no_carstate"
  return (v_ego <= START_MAX_VEGO_MS), v_ego, "onroad_carstate"


def _http_post_json(path: str, payload: Dict[str, Any], timeout: float = 12.0) -> Dict[str, Any]:
  url = f"{ASSIST_BASE_URL}{path}"
  data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
  req = urllib.request.Request(
    url,
    data=data,
    headers={"Content-Type": "application/json", "User-Agent": "C3-RemoteAssist/1.0"},
    method="POST",
  )
  try:
    with urllib.request.urlopen(req, timeout=timeout) as resp:
      body = resp.read().decode("utf-8", errors="replace")
      return json.loads(body) if body else {"ok": True}
  except urllib.error.HTTPError as e:
    err_body = ""
    try:
      err_body = e.read().decode("utf-8", errors="replace")
    except Exception:
      pass
    raise RuntimeError(f"HTTP {e.code}: {err_body or e.reason}") from e
  except Exception as e:
    raise RuntimeError(f"network error: {e}") from e


def install_temp_pubkeys(pubkeys: List[str], auth_keys_path: Optional[str] = None) -> int:
  auth_keys_path = auth_keys_path or DEFAULT_AUTHORIZED_KEYS
  cleaned = [k.strip() for k in pubkeys if isinstance(k, str) and k.strip().startswith("ssh-")]
  if not cleaned:
    return 0

  parent = os.path.dirname(auth_keys_path)
  if parent and parent != "/tmp":
    os.makedirs(parent, mode=0o700, exist_ok=True)
    if os.path.basename(parent) == ".ssh":
      try:
        os.chmod(parent, 0o700)
      except OSError:
        pass

  existing_lines: List[str] = []
  if os.path.exists(auth_keys_path):
    with open(auth_keys_path, "r", encoding="utf-8", errors="ignore") as f:
      existing_lines = [line.rstrip("\n") for line in f]

  # Strip any stale c3assist-temp entries first
  kept = [line for line in existing_lines if not line.rstrip().endswith(TEMP_KEY_TAG)]
  added = 0
  for key in cleaned:
    entry = f"{key} {TEMP_KEY_TAG}"
    kept.append(entry)
    added += 1

  tmp_path = f"{auth_keys_path}.c3assist.tmp"
  with open(tmp_path, "w", encoding="utf-8") as f:
    f.write("\n".join(kept).rstrip("\n") + "\n")
  try:
    os.chmod(tmp_path, 0o600)
  except OSError:
    pass
  os.replace(tmp_path, auth_keys_path)
  return added


def remove_temp_pubkeys(auth_keys_path: Optional[str] = None) -> int:
  auth_keys_path = auth_keys_path or DEFAULT_AUTHORIZED_KEYS
  if not os.path.exists(auth_keys_path):
    return 0
  with open(auth_keys_path, "r", encoding="utf-8", errors="ignore") as f:
    lines = [line.rstrip("\n") for line in f]

  kept = [line for line in lines if not line.rstrip().endswith(TEMP_KEY_TAG)]
  removed = len(lines) - len(kept)
  if removed <= 0:
    return 0

  tmp_path = f"{auth_keys_path}.c3assist.tmp"
  with open(tmp_path, "w", encoding="utf-8") as f:
    content = "\n".join(kept).rstrip("\n")
    f.write((content + "\n") if content else "")
  try:
    os.chmod(tmp_path, 0o600)
  except OSError:
    pass
  os.replace(tmp_path, auth_keys_path)
  return removed


def _cleanup_tunnel_files() -> None:
  try:
    if os.path.exists(TUNNEL_KEY_PATH):
      os.remove(TUNNEL_KEY_PATH)
  except OSError:
    pass
  try:
    remove_temp_pubkeys()
  except Exception:
    pass


def _watchdog_loop(stop_event: threading.Event, device_id: str, port: int, started_at: float) -> None:
  last_hb = time.monotonic()
  while not stop_event.wait(WATCHDOG_POLL_SECONDS):
    with _state_lock:
      proc = _state.get("proc")
      active = _state.get("active")
    if not active or proc is None:
      return

    # 1. Process exited unexpectedly
    if proc.poll() is not None:
      stop_remote_assist(reason="tunnel_exited")
      return

    # 2. Session timeout (30 min)
    if (time.monotonic() - started_at) >= MAX_SESSION_SECONDS:
      stop_remote_assist(reason="timeout_30m")
      return

    # 3. Vehicle movement safety check
    v_ego = 0.0
    if _read_param_bool("IsOnroad", default=False):
      sampled = _sample_vego()
      if sampled is not None:
        v_ego = sampled
        if v_ego > STOP_MAX_VEGO_MS:
          stop_remote_assist(reason=f"vehicle_moving_{v_ego:.2f}ms")
          return

    # 4. Periodic heartbeat
    now = time.monotonic()
    if (now - last_hb) >= HEARTBEAT_INTERVAL_SECONDS:
      last_hb = now
      try:
        _http_post_json("/api/heartbeat", {
          "device_id": device_id,
          "port": port,
          "v_ego": round(v_ego, 2),
        }, timeout=8.0)
      except Exception:
        pass


def get_remote_assist_status() -> Dict[str, Any]:
  with _state_lock:
    proc = _state.get("proc")
    running = bool(_state.get("active") and proc is not None and proc.poll() is None)
    remaining = 0
    if running and _state.get("started_at"):
      remaining = max(0, int(MAX_SESSION_SECONDS - (time.monotonic() - float(_state["started_at"]))))
    return {
      "active": running,
      "port": _state.get("port") if running else None,
      "device_id": _state.get("device_id") or "",
      "console_url": _state.get("console_url") or f"{ASSIST_BASE_URL}/",
      "remaining_sec": remaining,
      "last_reason": _state.get("last_reason") or "",
    }


def start_remote_assist() -> Dict[str, Any]:
  stationary, v_ego, reason = is_vehicle_stationary()
  if not stationary:
    if reason == "onroad_no_carstate":
      msg = "安全限制：未能读取实时车速，请挂 P 挡保持车速为 0（或稍等 3 秒）后重试。"
    else:
      msg = f"安全限制：当前车速 {v_ego * 3.6:.1f} km/h，仅允许车速为 0 时开启远程协助。"
    return {"ok": False, "error": msg, "error_code": "VEHICLE_NOT_STATIONARY", "out": msg}

  # If already active, return current session info
  status = get_remote_assist_status()
  if status["active"]:
    msg = (
      f"远程协助已处于开启状态\n"
      f"设备ID: {status['device_id']}\n"
      f"映射端口: {status['port']}\n"
      f"剩余时长: {status['remaining_sec'] // 60} 分钟\n"
      f"控制台: {status['console_url']}"
    )
    return {
      "ok": True,
      "already_active": True,
      "port": status["port"],
      "device_id": status["device_id"],
      "console_url": status["console_url"],
      "out": msg,
    }

  meta = get_device_metadata()
  try:
    reg = _http_post_json("/api/register", {
      **meta,
      "v_ego": round(max(0.0, v_ego), 2),
    })
  except Exception as e:
    msg = f"连接远程协助服务器失败: {e}"
    return {"ok": False, "error": msg, "error_code": "ASSIST_REGISTER_FAILED", "out": msg}

  if not reg.get("ok"):
    msg = f"注册远程协助失败: {reg.get('error') or 'unknown error'}"
    return {"ok": False, "error": msg, "error_code": "ASSIST_REGISTER_FAILED", "out": msg}

  port = int(reg["port"])
  host = str(reg.get("host") or "carkeyai.cn")
  ssh_port = int(reg.get("ssh_port") or 22)
  user = str(reg.get("user") or "c3tunnel")
  priv_key = str(reg.get("key") or "")
  assist_pubkeys = reg.get("assist_pubkeys") or []
  console_url = str(reg.get("console_url") or f"{ASSIST_BASE_URL}/")

  if not priv_key:
    msg = "服务器未下发隧道密钥"
    return {"ok": False, "error": msg, "error_code": "ASSIST_NO_KEY", "out": msg}

  _ensure_ssh_enabled()
  try:
    install_temp_pubkeys(assist_pubkeys)
  except Exception as e:
    msg = f"写入临时协助公钥失败: {e}"
    return {"ok": False, "error": msg, "error_code": "ASSIST_PUBKEY_FAILED", "out": msg}

  try:
    fd = os.open(TUNNEL_KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
      f.write(priv_key.rstrip("\n") + "\n")
    os.chmod(TUNNEL_KEY_PATH, 0o600)
  except Exception as e:
    _cleanup_tunnel_files()
    msg = f"写入隧道密钥失败: {e}"
    return {"ok": False, "error": msg, "error_code": "ASSIST_KEY_WRITE_FAILED", "out": msg}

  ssh_cmd = [
    "ssh", "-N",
    "-o", "BatchMode=yes",
    "-o", "StrictHostKeyChecking=no",
    "-o", "UserKnownHostsFile=/dev/null",
    "-o", "ExitOnForwardFailure=yes",
    "-o", "ServerAliveInterval=15",
    "-o", "ServerAliveCountMax=3",
    "-o", "ConnectTimeout=10",
    "-p", str(ssh_port),
    "-i", TUNNEL_KEY_PATH,
    "-R", f"127.0.0.1:{port}:127.0.0.1:22",
    f"{user}@{host}",
  ]

  try:
    proc = subprocess.Popen(
      ssh_cmd,
      stdin=subprocess.DEVNULL,
      stdout=subprocess.PIPE,
      stderr=subprocess.PIPE,
      text=True,
    )
  except Exception as e:
    _cleanup_tunnel_files()
    msg = f"启动 SSH 隧道失败: {e}"
    return {"ok": False, "error": msg, "error_code": "ASSIST_SSH_SPAWN_FAILED", "out": msg}

  # Wait briefly to verify tunnel didn't fail immediately
  time.sleep(1.5)
  if proc.poll() is not None:
    err_out = ""
    try:
      _, stderr = proc.communicate(timeout=2)
      err_out = (stderr or "").strip()
    except Exception:
      pass
    _cleanup_tunnel_files()
    try:
      _http_post_json("/api/unregister", {"device_id": meta["device_id"], "port": port}, timeout=5.0)
    except Exception:
      pass
    msg = f"远程协助隧道建立失败: {err_out or f'exit={proc.returncode}'}"
    return {"ok": False, "error": msg, "error_code": "ASSIST_TUNNEL_FAILED", "out": msg}

  stop_event = threading.Event()
  started_at = time.monotonic()
  watchdog = threading.Thread(
    target=_watchdog_loop,
    args=(stop_event, meta["device_id"], port, started_at),
    name="c3-assist-watchdog",
    daemon=True,
  )

  with _state_lock:
    _state.update({
      "active": True,
      "proc": proc,
      "port": port,
      "device_id": meta["device_id"],
      "console_url": console_url,
      "started_at": started_at,
      "stop_event": stop_event,
      "watchdog": watchdog,
      "last_reason": "",
    })
  watchdog.start()

  msg = (
    f"远程协助已开启（无需密码，行车或 30 分钟后自动断开）\n"
    f"设备ID: {meta['device_id']}\n"
    f"车型: {meta['car']}\n"
    f"映射端口: {port}\n"
    f"控制台: {console_url}"
  )
  return {
    "ok": True,
    "port": port,
    "device_id": meta["device_id"],
    "console_url": console_url,
    "out": msg,
  }


def stop_remote_assist(reason: str = "manual") -> Dict[str, Any]:
  with _state_lock:
    proc = _state.get("proc")
    stop_event = _state.get("stop_event")
    device_id = _state.get("device_id") or ""
    port = _state.get("port")
    was_active = bool(_state.get("active"))
    _state.update({
      "active": False,
      "proc": None,
      "port": None,
      "started_at": 0.0,
      "stop_event": None,
      "watchdog": None,
      "last_reason": reason,
    })

  if stop_event is not None:
    stop_event.set()

  if proc is not None:
    try:
      proc.terminate()
      proc.wait(timeout=3)
    except Exception:
      try:
        proc.kill()
      except Exception:
        pass

  _cleanup_tunnel_files()

  if device_id or port:
    try:
      _http_post_json("/api/unregister", {"device_id": device_id, "port": port}, timeout=6.0)
    except Exception:
      pass

  msg = "远程协助已关闭，临时密钥已清理。" if was_active else "当前未开启远程协助（已确认清理临时密钥）。"
  return {"ok": True, "was_active": was_active, "reason": reason, "out": msg}


def _tail_file(path: str, max_lines: int = 120) -> str:
  try:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
      lines = f.readlines()
    return "".join(lines[-max_lines:]).strip()
  except Exception as e:
    return f"<read error: {e}>"


def collect_diagnostic_text(meta: Optional[Dict[str, str]] = None) -> str:
  meta = meta or get_device_metadata()
  git_cwd = REPO_DIR if os.path.isdir(REPO_DIR) else None
  sections: List[str] = []

  sections.append(
    "=== DEVICE & BUILD ===\n"
    f"device_id: {meta.get('device_id', '')}\n"
    f"car: {meta.get('car', '')}\n"
    f"branch: {meta.get('branch', '')}\n"
    f"commit: {meta.get('commit', '')}\n"
    f"IsOnroad: {_read_param_bool('IsOnroad')}\n"
    f"UseLaneLineSpeed: {_read_param_str('UseLaneLineSpeed')}\n"
    f"SshEnabled: {_read_param_bool('SshEnabled')}\n"
    f"time: {time.strftime('%Y-%m-%d %H:%M:%S')}"
  )

  if git_cwd:
    sections.append(
      "=== GIT ===\n"
      + _run_cmd(["git", "log", "-n", "5", "--oneline"], cwd=git_cwd)
      + "\n--- status ---\n"
      + (_run_cmd(["git", "status", "--short"], cwd=git_cwd) or "(clean)")
    )

  sections.append(
    "=== SYSTEM ===\n"
    + _run_cmd(["uptime"])
    + "\n"
    + _run_cmd(["df", "-h", "/data"])
    + "\n"
    + _run_cmd(["free", "-m"])
  )

  ps_out = _run_cmd(["ps", "-ef"])
  if ps_out:
    interesting = [
      line for line in ps_out.splitlines()
      if any(k in line for k in ("openpilot", "plannerd", "controlsd", "modeld", "pandad", "card", "carrot", "python", "sshd"))
    ]
    sections.append("=== PROCESSES ===\n" + "\n".join(interesting[:60]))

  # Latest crash files
  crash_files = sorted(
    glob.glob(os.path.join(CRASH_DIR, "*")),
    key=lambda p: os.path.getmtime(p) if os.path.isfile(p) else 0,
    reverse=True,
  )
  crash_files = [p for p in crash_files if os.path.isfile(p)][:3]
  if crash_files:
    crash_blocks = []
    for path in crash_files:
      mtime = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(path)))
      crash_blocks.append(f"--- {os.path.basename(path)} ({mtime}) ---\n{_tail_file(path, 120)}")
    sections.append("=== LATEST CRASHES ===\n" + "\n\n".join(crash_blocks))
  else:
    sections.append("=== LATEST CRASHES ===\n(none)")

  # Tmux pane capture or saved tmux.log
  tmux_out = _run_cmd(["tmux", "capture-pane", "-pq", "-S-300"])
  if tmux_out and not tmux_out.startswith("<error:") and "no server running" not in tmux_out.lower():
    sections.append("=== TMUX PANE ===\n" + "\n".join(tmux_out.splitlines()[-180:]))
  elif os.path.isfile(TMUX_LOG_PATH):
    sections.append("=== TMUX LOG ===\n" + _tail_file(TMUX_LOG_PATH, 180))

  body = "\n\n".join(sections)
  if len(body.encode("utf-8")) > MAX_DIAG_BYTES:
    body = body.encode("utf-8")[-MAX_DIAG_BYTES:].decode("utf-8", errors="ignore")
  return body


def upload_diagnostic_bundle() -> Dict[str, Any]:
  meta = get_device_metadata()
  content = collect_diagnostic_text(meta)
  summary = f"{meta.get('car', 'unknown')} | {meta.get('branch', '')}@{meta.get('commit', '')}"
  try:
    res = _http_post_json("/api/upload_diag", {
      **meta,
      "summary": summary,
      "content": content,
    }, timeout=20.0)
  except Exception as e:
    msg = f"上传诊断日志失败: {e}"
    return {"ok": False, "error": msg, "error_code": "DIAG_UPLOAD_FAILED", "out": msg}

  if not res.get("ok"):
    msg = f"上传诊断日志失败: {res.get('error') or 'unknown error'}"
    return {"ok": False, "error": msg, "error_code": "DIAG_UPLOAD_FAILED", "out": msg}

  diag_id = str(res.get("id") or "")
  diag_url = str(res.get("url") or f"{ASSIST_BASE_URL}/api/diag/{diag_id}")
  msg = (
    f"诊断日志已上传\n"
    f"编号: {diag_id}\n"
    f"车型: {meta.get('car', 'unknown')}\n"
    f"查看地址: {diag_url}\n"
    f"控制台: {ASSIST_BASE_URL}/"
  )
  return {
    "ok": True,
    "id": diag_id,
    "url": diag_url,
    "console_url": f"{ASSIST_BASE_URL}/",
    "out": msg,
  }
