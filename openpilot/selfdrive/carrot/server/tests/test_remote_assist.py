"""Unit tests for C3 Remote Assist & One-Click Diagnostic Upload."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from unittest import mock

from openpilot.selfdrive.carrot.server.services import remote_assist


def _load_actions_module():
  actions_path = Path(__file__).resolve().parents[1] / "features" / "tools" / "actions.py"
  spec = importlib.util.spec_from_file_location("carrot_tools_actions", actions_path)
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return module


def test_tool_actions_registered():
  actions = _load_actions_module()
  for action in ("remote_assist_start", "remote_assist_stop", "remote_assist_diag"):
    assert actions.is_known_action(action)
    assert actions.validate_action(action) is None


def test_temp_pubkeys_install_and_remove(tmp_path):
  auth_keys = tmp_path / "authorized_keys"
  auth_keys.write_text("ssh-ed25519 AAAAExistingUserKey user@laptop\n", encoding="utf-8")

  added = remote_assist.install_temp_pubkeys(
    [
      "ssh-ed25519 AAAATempKeyOne assist@server",
      "ssh-ed25519 AAAATempKeyTwo assist@mac",
      "invalid-line-ignored",
    ],
    auth_keys_path=str(auth_keys),
  )
  assert added == 2
  text = auth_keys.read_text(encoding="utf-8")
  assert "AAAAExistingUserKey user@laptop" in text
  assert text.count(remote_assist.TEMP_KEY_TAG) == 2

  removed = remote_assist.remove_temp_pubkeys(auth_keys_path=str(auth_keys))
  assert removed == 2
  cleaned = auth_keys.read_text(encoding="utf-8")
  assert "AAAAExistingUserKey user@laptop" in cleaned
  assert remote_assist.TEMP_KEY_TAG not in cleaned


def test_start_rejects_when_vehicle_moving():
  with mock.patch.object(remote_assist, "is_vehicle_stationary", return_value=(False, 5.0, "onroad_carstate")):
    res = remote_assist.start_remote_assist()
  assert res["ok"] is False
  assert res["error_code"] == "VEHICLE_NOT_STATIONARY"
  assert "18.0 km/h" in res["error"]


def test_start_rejects_when_onroad_without_carstate():
  with mock.patch.object(remote_assist, "is_vehicle_stationary", return_value=(False, -1.0, "onroad_no_carstate")):
    res = remote_assist.start_remote_assist()
  assert res["ok"] is False
  assert res["error_code"] == "VEHICLE_NOT_STATIONARY"


def test_start_and_stop_lifecycle(tmp_path):
  auth_keys = tmp_path / "authorized_keys"
  tunnel_key = tmp_path / "tunnel_key"

  fake_proc = mock.MagicMock()
  fake_proc.poll.return_value = None

  with (
    mock.patch.object(remote_assist, "DEFAULT_AUTHORIZED_KEYS", str(auth_keys)),
    mock.patch.object(remote_assist, "TUNNEL_KEY_PATH", str(tunnel_key)),
    mock.patch.object(remote_assist, "is_vehicle_stationary", return_value=(True, 0.0, "offroad")),
    mock.patch.object(remote_assist, "get_device_metadata", return_value={
      "device_id": "test-elantra-01",
      "car": "HYUNDAI_ELANTRA_2021",
      "branch": "egpucp",
      "commit": "abc1234",
    }),
    mock.patch.object(remote_assist, "_http_post_json", return_value={
      "ok": True,
      "port": 22101,
      "host": "carkeyai.cn",
      "ssh_port": 22,
      "user": "c3tunnel",
      "key": "-----BEGIN OPENSSH PRIVATE KEY-----\nFAKE\n-----END OPENSSH PRIVATE KEY-----",
      "assist_pubkeys": ["ssh-ed25519 AAAATestKey assist@carkeyai"],
      "console_url": "https://carkeyai.cn/c3assist/",
    }),
    mock.patch.object(remote_assist, "_ensure_ssh_enabled"),
    mock.patch.object(remote_assist.subprocess, "Popen", return_value=fake_proc),
    mock.patch.object(remote_assist.time, "sleep"),
  ):
    start_res = remote_assist.start_remote_assist()
    assert start_res["ok"] is True
    assert start_res["port"] == 22101
    assert os.path.exists(tunnel_key)
    assert remote_assist.TEMP_KEY_TAG in auth_keys.read_text(encoding="utf-8")

    stop_res = remote_assist.stop_remote_assist(reason="test_done")
    assert stop_res["ok"] is True
    assert stop_res["was_active"] is True
    assert not os.path.exists(tunnel_key)
    assert remote_assist.TEMP_KEY_TAG not in auth_keys.read_text(encoding="utf-8")
    fake_proc.terminate.assert_called_once()


def test_upload_diagnostic_bundle():
  with (
    mock.patch.object(remote_assist, "get_device_metadata", return_value={
      "device_id": "test-elantra-01",
      "car": "HYUNDAI_ELANTRA_2021",
      "branch": "egpucp",
      "commit": "abc1234",
    }),
    mock.patch.object(remote_assist, "collect_diagnostic_text", return_value="=== TEST DIAG ==="),
    mock.patch.object(remote_assist, "_http_post_json", return_value={
      "ok": True,
      "id": "DX-1234",
      "url": "https://carkeyai.cn/c3assist/api/diag/DX-1234",
    }) as mock_post,
  ):
    res = remote_assist.upload_diagnostic_bundle()
  assert res["ok"] is True
  assert res["id"] == "DX-1234"
  assert "DX-1234" in res["out"]
  mock_post.assert_called_once()
