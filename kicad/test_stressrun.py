"""stressrun.py: profiles, noise from noiserate.py, the verdict, and a real run in QEMU."""
import json
import os
import shutil
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "firmware"))
import boards  # noqa: E402
import stressrun  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
CARRIER = os.path.join(FIX, "carrier-touch.kicad_pcb")


def test_profile_defaults_and_always_checked_failures():
    p = stressrun.load_profile({})
    assert p["duration_s"] == 10 and p["no_reboot"] is True
    assert "Guru Meditation" in p["fail"] and p["expect"] == []


@pytest.mark.parametrize("bad, match", [
    ({"duraton_s": 5}, "unknown profile keys"),
    ({"duration_s": 0}, "positive"),
    ({"bus_noise": [{"ber": 1e-6}]}, "names no devices"),
    ({"bus_noise": [{"devices": ["sd"], "ber": 2}]}, "not a probability"),
    ({"pin_glitch": [{"pin": 3, "rate": -1}]}, "must not be negative"),
])
def test_bad_profiles_are_refused(bad, match):
    with pytest.raises(ValueError, match=match):
        stressrun.load_profile(bad)


def test_noise_comes_from_a_noiserate_result(tmp_path):
    (tmp_path / "rates.json").write_text(json.dumps(
        {"victims": {"SP2_MISO": {"ber": 3e-7, "nack": 3e-7}, "SP2_CS": {"aggressors": {}}}}))
    p = stressrun.load_profile({"noiserate": {"file": "rates.json", "devices": {"SP2_MISO": "sd"}}},
                               base_dir=str(tmp_path))
    assert p["bus_noise"] == [{"devices": ["sd"], "ber": 3e-7, "nack": 3e-7, "burst": 1,
                               "source": "noiserate SP2_MISO"}]
    with pytest.raises(ValueError, match="no rate for net SP2_CS"):
        stressrun.load_profile({"noiserate": {"file": "rates.json", "devices": {"SP2_CS": "lcd"}}},
                               base_dir=str(tmp_path))


def test_device_ids_and_unknown_devices_refused():
    ids = stressrun.device_ids(["-device", "ili9341,bus=spi2,cs=0,id=lcd", "-machine", "esp32s3",
                                "-device", "xpt2046,bus=spi2,cs=1,id=touch"])
    assert ids == ["lcd", "touch"]
    p = stressrun.load_profile({"bus_noise": [{"devices": ["sd"], "ber": 1e-6}]})
    with pytest.raises(ValueError, match="sd, not on this board"):
        stressrun.noise_args(p, ids)
    p = stressrun.load_profile({"bus_noise": [{"devices": ["touch"], "ber": 1e-6}],
                                "pin_glitch": [{"pin": 3, "rate": 2}]})
    args = stressrun.noise_args(p, ids)
    assert "bus-noise,id=stress_noise0,devices=touch,ber=1e-06,nack=0,burst=1,seed=1" in args
    assert any(a.startswith("pin-glitch,id=stress_glitch0") for a in args)


def test_verdict():
    p = stressrun.load_profile({"expect": ["ready"], "fail": ["SD error"]})
    assert stressrun.verdict("boot\nready\n", p, False, None)["pass"]
    v = stressrun.verdict("boot\nSD error 5\n", p, True, 0)
    assert not v["pass"]
    assert v["failures_seen"] == ["SD error"] and v["expected_missing"] == ["ready"]
    assert any("QEMU ended early" in r for r in v["reasons"])
    assert not stressrun.verdict("Guru Meditation Error\nready", p, False, None)["pass"]


@pytest.mark.skipif(not shutil.which(boards.QEMU) and not os.path.exists(boards.QEMU), reason="no QEMU")
def test_a_real_run_on_a_board_from_kicad(tmp_path):
    """A blank image on the fixture board, with bus noise on its touch controller (an
    XPT2046, kiboard id u2: ids are the parts' reference designators): QEMU
    runs the whole duration, the noise device exists and answers, and an expected line
    that never comes fails the verdict."""
    blank = tmp_path / "blank.bin"
    blank.write_bytes(b"\xff" * (4 << 20))
    p = stressrun.load_profile({"duration_s": 3, "no_reboot": False,
                                "bus_noise": [{"devices": ["u2"], "ber": 1e-3}]})
    r = stressrun.run(CARRIER, str(blank), p, tempfile.mkdtemp(dir=str(tmp_path)))
    assert r["pass"], r["reasons"]
    assert "u2" in r["devices"]
    assert "error" not in r["counters"]["stress_noise0"]
    p = stressrun.load_profile({"duration_s": 2, "no_reboot": False, "expect": ["never printed"]})
    r = stressrun.run(CARRIER, str(blank), p, tempfile.mkdtemp(dir=str(tmp_path)))
    assert not r["pass"] and r["expected_missing"] == ["never printed"]
