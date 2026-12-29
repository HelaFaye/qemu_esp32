"""The KiCad plugin's logic, without KiCad or wx: tested by kicad/test_stress_plugin.py.

The plugin runs kicad/stressrun.py in a separate Python, so KiCad's own Python needs none
of this repository's dependencies. This module finds the repository, keeps the last
choices per board, builds that command and turns its result into text.
"""
import json
import os

SETTINGS_SUFFIX = ".qemu-stress.json"


def repo_root(env=None):
    """The qemu_esp32 checkout: $QEMU_ESP32_ROOT, else the one this file lives in (the
    plugin directory is usually a symlink into KiCad's plugin folder, so the path is
    resolved first)."""
    env = os.environ if env is None else env
    if env.get("QEMU_ESP32_ROOT"):
        return os.path.abspath(env["QEMU_ESP32_ROOT"])
    here = os.path.dirname(os.path.realpath(__file__))
    return os.path.abspath(os.path.join(here, "..", "..", ".."))


def settings_path(board_path):
    return board_path + SETTINGS_SUFFIX


def load_settings(board_path):
    try:
        with open(settings_path(board_path), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(board_path, settings):
    with open(settings_path(board_path), "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=1)


def run_environment(environ, settings):
    """The runner's environment: KiCad's, plus the settings file's "env" (for example
    QEMU_XTENSA and QEMU_BIOS, which a desktop-launched KiCad usually lacks)."""
    env = dict(environ)
    extra = settings.get("env", {})
    if not isinstance(extra, dict) or not all(isinstance(v, str) for v in extra.values()):
        raise ValueError("settings 'env' must map names to strings")
    env.update(extra)
    return env


def build_command(root, python, board, flash, profile, out_json, workdir):
    """The stressrun.py command line."""
    for label, path in (("board", board), ("firmware image", flash), ("stress profile", profile)):
        if not path or not os.path.isfile(path):
            raise ValueError("%s not found: %s" % (label, path or "(none chosen)"))
    script = os.path.join(root, "kicad", "stressrun.py")
    if not os.path.isfile(script):
        raise ValueError("stressrun.py not found under %s; set QEMU_ESP32_ROOT" % root)
    return [python or "python3", script, board, flash, profile,
            "--workdir", workdir, "--json", out_json]


def display_size(width, height, max_w=320, max_h=320):
    """The size to show a screen at: a small one (an OLED) enlarged by a whole factor so its
    pixels stay sharp, a large one shrunk to fit; the aspect ratio is kept."""
    if width <= 0 or height <= 0:
        raise ValueError("empty screen")
    if width <= max_w and height <= max_h:
        k = max(1, min(max_w // width, max_h // height))
        return width * k, height * k
    s = min(max_w / width, max_h / height)
    return max(1, int(width * s)), max(1, int(height * s))


def screen_entries(result):
    """(label, png path, display size) for each captured screen the dialog can show; a
    capture that failed is listed in the summary text instead."""
    out = []
    for sc in result.get("screens", []):
        if sc.get("path") and os.path.isfile(sc["path"]):
            label = "%s at %.1f s: %dx%d, %s" % (
                sc["device"], sc["at_s"], sc["width"], sc["height"],
                "blank (one colour)" if sc.get("blank") else "%d colours" % sc["colours"])
            out.append((label, sc["path"], display_size(sc["width"], sc["height"])))
    return out


def summarize(result, max_log_lines=25):
    """The result dialog's text."""
    lines = ["PASS" if result.get("pass") else "FAIL"]
    for r in result.get("reasons", []):
        lines.append("  - " + r)
    if "ran_s" in result:
        lines.append("Ran %.1f s on devices: %s" % (result["ran_s"], ", ".join(result.get("devices", [])) or "none"))
    for n in result.get("noise", []):
        lines.append("Bus noise on %s: ber %.3g, nack %.3g (%s)"
                     % (", ".join(n["devices"]), n["ber"], n["nack"], n.get("source", "profile")))
    for g in result.get("glitches", []):
        lines.append("Pin glitches on GPIO%d: %g a second" % (g["pin"], g["rate"]))
    for name, c in sorted(result.get("counters", {}).items()):
        lines.append("  %s: %s" % (name, c))
    for sc in result.get("screens", []):
        if "error" in sc:
            lines.append("Screen %s at %.1f s: not captured (%s)" % (sc["device"], sc["at_s"], sc["error"]))
        else:
            lines.append("Screen %s at %.1f s: %dx%d, %s" % (
                sc["device"], sc["at_s"], sc["width"], sc["height"],
                "blank (one colour)" if sc.get("blank") else "%d colours" % sc["colours"]))
    if result.get("displays") and not result.get("screens"):
        lines.append("Displays %s: no screen captured (the run ended early)" % ", ".join(result["displays"]))
    if result.get("board_report"):
        lines += ["", "Board (kiboard):", result["board_report"].rstrip()]
    tail = result.get("log_tail", [])[-max_log_lines:]
    if tail:
        lines += ["", "Serial log (last %d lines):" % len(tail)] + tail
    if result.get("workdir"):
        lines += ["", "Logs: " + result["workdir"]]
    if result.get("note"):
        lines += ["", result["note"]]
    return "\n".join(lines)
