"""The KiCad plugin without KiCad: its logic (core.py), and that it registers one action
when pcbnew and wx are there (stand-in modules here)."""
import importlib
import json
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = os.path.join(HERE, "plugin")
sys.path.insert(0, PLUGIN_DIR)
from qemu_esp32_stress import core  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, ".."))


def test_repo_root_is_this_checkout_or_the_environment():
    assert core.repo_root({}) == ROOT
    assert core.repo_root({"QEMU_ESP32_ROOT": "/somewhere"}) == "/somewhere"


def test_settings_round_trip(tmp_path):
    board = str(tmp_path / "b.kicad_pcb")
    assert core.load_settings(board) == {}
    core.save_settings(board, {"flash": "/x.bin"})
    assert core.load_settings(board) == {"flash": "/x.bin"}
    assert core.settings_path(board).endswith(".kicad_pcb.qemu-stress.json")


def test_run_environment_adds_the_settings_env():
    env = core.run_environment({"PATH": "/bin"}, {"env": {"QEMU_XTENSA": "/q/qemu"}})
    assert env == {"PATH": "/bin", "QEMU_XTENSA": "/q/qemu"}
    with pytest.raises(ValueError):
        core.run_environment({}, {"env": {"X": 1}})


def test_build_command(tmp_path):
    files = {}
    for name in ("b.kicad_pcb", "f.bin", "p.json"):
        files[name] = str(tmp_path / name)
        open(files[name], "w").close()
    cmd = core.build_command(ROOT, None, files["b.kicad_pcb"], files["f.bin"], files["p.json"],
                             "/out.json", "/work")
    assert cmd[:2] == ["python3", os.path.join(ROOT, "kicad", "stressrun.py")]
    assert cmd[2:] == [files["b.kicad_pcb"], files["f.bin"], files["p.json"],
                       "--workdir", "/work", "--json", "/out.json"]
    with pytest.raises(ValueError, match="firmware image not found"):
        core.build_command(ROOT, None, files["b.kicad_pcb"], None, files["p.json"], "/o", "/w")
    with pytest.raises(ValueError, match="set QEMU_ESP32_ROOT"):
        core.build_command(str(tmp_path), None, files["b.kicad_pcb"], files["f.bin"],
                           files["p.json"], "/o", "/w")


def test_summary_text():
    text = core.summarize({"pass": False, "reasons": ["expected line not seen: ready"],
                           "ran_s": 3.0, "devices": ["lcd", "touch"],
                           "noise": [{"devices": ["touch"], "ber": 1e-3, "nack": 0, "source": "profile"}],
                           "counters": {"stress_noise0": {"flips": 12, "nacks": 0}},
                           "log_tail": ["boot", "panic"], "workdir": "/w",
                           "note": "An emulated run"})
    assert text.startswith("FAIL")
    for part in ("expected line not seen: ready", "lcd, touch", "ber 0.001", "flips",
                 "Serial log (last 2 lines)", "Logs: /w", "An emulated run"):
        assert part in text


def test_registers_one_action_inside_kicad(monkeypatch):
    registered = []

    class ActionPlugin:
        def register(self):
            self.defaults()
            registered.append(self)

    monkeypatch.setitem(sys.modules, "pcbnew", types.SimpleNamespace(ActionPlugin=ActionPlugin))
    wx = types.ModuleType("wx")
    wx.Dialog = type("Dialog", (), {})          # ResultDialog's base class
    monkeypatch.setitem(sys.modules, "wx", wx)
    for mod in ("qemu_esp32_stress.action", "qemu_esp32_stress"):
        sys.modules.pop(mod, None)
    pkg = importlib.import_module("qemu_esp32_stress")
    assert pkg.StressAction is not None
    assert len(registered) == 1
    action = registered[0]
    assert action.name.startswith("qemu_esp32") and action.show_toolbar_button
    for mod in ("qemu_esp32_stress.action", "qemu_esp32_stress"):
        sys.modules.pop(mod, None)


def test_registers_nothing_outside_kicad(monkeypatch):
    monkeypatch.delitem(sys.modules, "pcbnew", raising=False)
    sys.modules.pop("qemu_esp32_stress", None)
    pkg = importlib.import_module("qemu_esp32_stress")
    assert pkg.StressAction is None
    sys.modules.pop("qemu_esp32_stress", None)


@pytest.mark.parametrize("size, expected", [
    ((128, 64), (256, 128)),        # an OLED: whole-number enlargement
    ((320, 240), (320, 240)),
    ((480, 320), (320, 213)),       # shrunk to fit, aspect kept
    ((240, 320), (240, 320)),
])
def test_display_size(size, expected):
    assert core.display_size(*size) == expected


def test_screens_in_the_summary_and_the_dialog_list(tmp_path):
    png = tmp_path / "s.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    result = {"pass": True, "displays": ["j1", "oled"],
              "screens": [{"device": "j1", "at_s": 3.0, "path": str(png), "width": 320,
                           "height": 240, "colours": 1, "blank": True},
                          {"device": "oled", "at_s": 3.0, "error": "no console"}]}
    text = core.summarize(result)
    assert "Screen j1 at 3.0 s: 320x240, blank (one colour)" in text
    assert "Screen oled at 3.0 s: not captured (no console)" in text
    assert core.screen_entries(result) == [("j1 at 3.0 s: 320x240, blank (one colour)", str(png), (320, 240))]
    assert "the run ended early" in core.summarize({"pass": False, "displays": ["j1"], "screens": []})
