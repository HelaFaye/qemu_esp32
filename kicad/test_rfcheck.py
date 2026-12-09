"""rfcheck.py: circuitRF's reports mapped to KiCad nets. Offline from saved reports; with
circuitRF installed ($CIRCUITRF or circuitrf on PATH) also against the real thing."""
import json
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


def test_refuses_a_board_without_a_stackup(tmp_path):
    with pytest.raises(RuntimeError, match="Physical Stackup"):
        rfcheck.check(os.path.join(HERE, "fixtures", "carrier-touch.kicad_pcb"), "/nonexistent")


@pytest.mark.skipif(not rfcheck.find_circuitrf(), reason="circuitRF isn't installed")
def test_live():
    s = rfcheck.check(BOARD, rfcheck.find_circuitrf())
    assert s["nets"]["VDD"][0]["z0"][1] == pytest.approx(130.75, abs=0.5)
