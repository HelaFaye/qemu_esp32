"""rfcheck.py: circuitRF's reports mapped to KiCad nets. Offline from saved reports; with
circuitRF installed ($CIRCUITRF or circuitrf on PATH) also against the real thing."""
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rfcheck  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "circuitrf")
BOARD = os.path.join(FIX, "stackup-present.kicad_pcb")


def saved(name):
    return json.load(open(os.path.join(FIX, name)))["result"]


def test_segments_and_stackup():
    assert rfcheck.segments(BOARD) == [("F.Cu", (1.0, 1.0), (5.0, 1.0), "VDD")]
    assert rfcheck.has_stackup(BOARD)
    assert not rfcheck.has_stackup(os.path.join(HERE, "fixtures", "carrier-touch.kicad_pcb"))


def test_points_map_to_kicad():
    # circuitRF: um, y up; KiCad: mm, y down
    assert rfcheck.to_mm([5000, -1000]) == (5.0, 1.0)
    segs = rfcheck.segments(BOARD)
    assert rfcheck.net_at(segs, "F.Cu", [1000, -1000]) == "VDD"
    assert rfcheck.net_at(segs, "B.Cu", [1000, -1000]) is None
    assert rfcheck.net_at(segs, "F.Cu", [1200, -1000]) is None       # 0.2 mm off: no end


def test_summary_from_saved_reports():
    s = rfcheck.summarize(BOARD, saved("impedance.json")["impedance"], saved("review.json")["review"])
    (t,) = s["nets"]["VDD"]
    assert t["verdict"] == "fail" and t["type"] == "microstrip"
    assert t["z0"][1] == pytest.approx(130.75, abs=0.01)
    assert "stacked-traces" in s["review"]["ran"]
    assert "impedance" not in s["review"]["not_run"]
    assert "ground reference" in s["review"]["not_run"]["coupled-lines"]
    text = rfcheck.report(s)
    assert "VDD" in text and "FAIL" in text and "not run, coupled-lines" in text


def test_trace_capacitance_for_pinsim():
    # The fixture's VDD trace: 4 mm, 0.25 mm wide over 1.51 mm of eps_r 4.5, Z0 130.75 ohm
    # (circuitRF). Hammerstad: eps_eff = 2.75 + 1.75 / sqrt(1 + 12 / 0.1656) = 2.954
    assert rfcheck.stackup(BOARD)[3] == ("dielectric 1", "core", 1.51, 4.5)
    ee = rfcheck.eps_eff(rfcheck.stackup(BOARD), "F.Cu", 250, "microstrip")
    assert ee == pytest.approx(2.9545, abs=1e-3)
    # Its own Z0 (60 / sqrt(eps_eff) ln(8h/w + w/4h)) is 135 ohm: within 4 % of circuitRF's
    assert 60 / math.sqrt(ee) * math.log(8 / (0.25 / 1.51) + 0.25 / 1.51 / 4) == pytest.approx(130.75, rel=0.04)
    s = rfcheck.summarize(BOARD, saved("impedance.json")["impedance"], None)
    (t,) = s["nets"]["VDD"]
    assert t["c_pf"] == pytest.approx(4e-3 * math.sqrt(ee) / (299792458.0 * t["z0"][1]) * 1e12)
    assert t["c_pf"] == pytest.approx(0.175, abs=1e-3)                 # 4 mm: under a pF
    # A solder mask with its own epsilon_r over the trace changes nothing: the core is
    # what the trace is over (it used to take the mask, 10 um thick, as its dielectric)
    masked = [("F.Mask", "Top Solder Mask", 0.01, 3.3), ("F.Cu", "copper", 0.035, None),
              ("dielectric 1", "core", 1.51, 4.5), ("B.Cu", "copper", 0.035, None),
              ("B.Mask", "Bottom Solder Mask", 0.01, 3.3)]
    assert rfcheck.eps_eff(masked, "F.Cu", 250, "microstrip") == pytest.approx(ee)
    assert rfcheck.eps_eff(masked, "B.Cu", 250, "microstrip") == pytest.approx(ee)
    assert rfcheck.eps_eff(masked, "B.Cu", 250, "stripline") == 4.5
    board, missing = rfcheck.pin_board(s, {"GPIO9": "VDD", "GPIO10": "SDA"})
    assert board["pins"]["GPIO9"]["c_trace"] == pytest.approx(t["c_pf"] * 1e-12)
    assert missing == ["GPIO10 (SDA)"]


def test_refuses_a_board_without_a_stackup(tmp_path):
    with pytest.raises(RuntimeError, match="Physical Stackup"):
        rfcheck.check(os.path.join(HERE, "fixtures", "carrier-touch.kicad_pcb"), "/nonexistent")


@pytest.mark.skipif(not rfcheck.find_circuitrf(), reason="circuitRF isn't installed")
def test_live():
    s = rfcheck.check(BOARD, rfcheck.find_circuitrf())
    assert s["nets"]["VDD"][0]["z0"][1] == pytest.approx(130.75, abs=0.5)
