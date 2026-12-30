"""emsim.py: a board's copper and ports for openEMS, and the reduction of its S-parameters.
None of this needs openEMS: the geometry is plain Python, and the reduction is checked on
S-parameters computed in closed form for an ideal line."""
import cmath
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import emsim  # noqa: E402

# Two copper layers over 1.11 mm FR4; SIG runs from pad A1 (F.Cu) along y = 10 to pad B1;
# OTH runs parallel at y = 12; ground copper (GND) fills a strip at y = 13..15 on F.Cu and
# the whole board on B.Cu; one via ties them.
BOARD = """(kicad_pcb (version 20241229) (generator "test")
  (setup (stackup
    (layer "F.Cu" (type "copper") (thickness 0.035))
    (layer "dielectric 1" (type "core") (thickness 1.11) (material "FR4") (epsilon_r 4.5)
      (loss_tangent 0.02))
    (layer "B.Cu" (type "copper") (thickness 0.035))))
  (net 0 "")
  (net 1 "SIG")
  (net 2 "GND")
  (net 3 "OTH")
  (gr_line (start 0 0) (end 30 0) (layer "Edge.Cuts"))
  (gr_line (start 30 0) (end 30 20) (layer "Edge.Cuts"))
  (gr_line (start 30 20) (end 0 20) (layer "Edge.Cuts"))
  (gr_line (start 0 20) (end 0 0) (layer "Edge.Cuts"))
  (footprint "test:pad" (layer "F.Cu") (at 5 10)
    (property "Reference" "A")
    (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "SIG")))
  (footprint "test:pad" (layer "F.Cu") (at 25 10 90)
    (property "Reference" "B")
    (pad "1" smd rect (at 0 0 90) (size 1 1) (layers "F.Cu") (net 1 "SIG")))
  (footprint "test:pad" (layer "F.Cu") (at 5 12)
    (property "Reference" "C")
    (pad "1" thru_hole circle (at 0 0) (size 1.2 1.2) (drill 0.6) (layers "*.Cu")
      (net 3 "OTH")))
  (segment (start 5 10) (end 25 10) (width 0.25) (layer "F.Cu") (net 1))
  (segment (start 5 12) (end 25 12) (width 0.25) (layer "F.Cu") (net 3))
  (via (at 28 14) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2))
  (zone (net 2) (net_name "GND") (layer "F.Cu")
    (filled_polygon (layer "F.Cu") (pts (xy 0 13) (xy 30 13) (xy 30 15) (xy 0 15))))
  (zone (net 2) (net_name "GND") (layer "B.Cu")
    (filled_polygon (layer "B.Cu") (pts (xy 0 0) (xy 30 0) (xy 30 20) (xy 0 20))))
)
"""


@pytest.fixture
def geo(tmp_path):
    p = tmp_path / "b.kicad_pcb"
    p.write_text(BOARD)
    return emsim.board(str(p))


def test_stackup_and_outline(geo):
    st = geo["stackup"]
    assert st["z"] == {"F.Cu": 1.11, "B.Cu": 0.0}
    assert (st["epsilon_r"], st["loss_tangent"], st["copper_t"]) == (4.5, 0.02, 0.035)
    assert geo["outline"] == (0.0, 0.0, 30.0, 20.0)


def test_copper_items(geo):
    kinds = sorted((c["kind"], c["layer"], c["net"]) for c in geo["copper"])
    assert ("track", "F.Cu", "SIG") in kinds and ("track", "F.Cu", "OTH") in kinds
    assert ("zone", "B.Cu", "GND") in kinds and ("zone", "F.Cu", "GND") in kinds
    # the via on both layers; the drilled pad on both layers, with its barrel
    assert kinds.count(("via", "F.Cu", "GND")) == 1 and kinds.count(("via", "B.Cu", "GND")) == 1
    assert kinds.count(("pad", "F.Cu", "OTH")) == 1 and kinds.count(("pad", "B.Cu", "OTH")) == 1
    assert sorted(round(b["r"], 3) for b in geo["barrels"]) == [0.15, 0.3]
    # a 20 mm segment 0.25 wide, square ends extended by w / 2
    seg = [c for c in geo["copper"] if c["kind"] == "track" and c["net"] == "SIG"][0]
    xs = sorted(p[0] for p in seg["poly"])
    ys = sorted(p[1] for p in seg["poly"])
    assert (xs[0], xs[-1]) == (pytest.approx(4.875), pytest.approx(25.125))
    assert (ys[0], ys[-1]) == (pytest.approx(9.875), pytest.approx(10.125))
    # the rotated footprint's pad stays a 1 x 1 square at (25, 10)
    pad = [c for c in geo["copper"] if c.get("ref") == "B.1"][0]
    assert sorted(round(p[0], 6) for p in pad["poly"]) == [24.5, 24.5, 25.5, 25.5]


def test_port_goes_the_shortest_clear_way_to_ground(geo):
    # A.1 at (5, 10): straight down (+y) it would cross OTH's track at y = 12, so the port
    # must not go that way; on F.Cu the ground strip is the only reference: no clear path
    with pytest.raises(ValueError):
        emsim.port(geo, "A.1", "GND", layer="F.Cu")
    # C.1 (OTH, drilled) at (5, 12): +y reaches the F.Cu ground strip at y = 13 after its
    # pad edge at 12.6: a 0.4 mm port along y, on F.Cu
    p = emsim.port(geo, "C.1", "GND", layer="F.Cu")
    assert (p["layer"], p["dir"], p["ground_net"]) == ("F.Cu", "y", "GND")
    assert p["start"] == (pytest.approx(5.0), pytest.approx(12.6))
    assert p["stop"] == (pytest.approx(5.0), pytest.approx(13.0))
    assert p["gap_mm"] == pytest.approx(0.4) and p["z"] == 1.11


def test_a_port_does_not_run_along_its_own_track(geo):
    # B.1 at (25, 10): its track runs -x to A.1; with ground only past A.1's end (a
    # reference strip at x = 3..4), the -x path lies over its own track: refused
    emsim.add_reference(geo, "GND", 3.0, 9.0, 4.0, 11.0, layer="F.Cu")
    with pytest.raises(ValueError):
        emsim.port(geo, "B.1", "GND", layer="F.Cu")


def test_reference_copper_joins_the_model(geo):
    # A bar past the board's right edge, through the board, and a front-only tab
    emsim.add_reference(geo, "GND", 30.5, 0.0, 31.5, 20.0)
    emsim.add_reference(geo, "GND", 26.0, 9.5, 30.6, 10.5, layer="F.Cu")
    refs = [c for c in geo["copper"] if c["kind"] == "reference"]
    assert sorted(c["layer"] for c in refs) == ["B.Cu", "F.Cu", "F.Cu"]
    assert geo["references"][0] == {"net": "GND", "box": [30.5, 0.0, 31.5, 20.0], "layer": None}
    # B.1 (edge at x = 25.5) now reaches the tab 0.5 mm away along +x
    p = emsim.port(geo, "B.1", "GND", layer="F.Cu")
    assert (p["dir"], p["ground_net"]) == ("x", "GND")
    assert p["start"][0] == pytest.approx(25.5) and p["stop"][0] == pytest.approx(26.0)
    assert p["gap_mm"] == pytest.approx(0.5)


def ideal_line(f, z0, td, zref=50.0):
    """S11, S21 of a lossless line of impedance z0 and delay td between zref ports"""
    g = (z0 - zref) / (z0 + zref)
    s11, s21 = [], []
    for fk in f:
        p = cmath.exp(-1j * 2 * math.pi * fk * td)
        d = 1 - g * g * p * p
        a, b = g * (1 - p * p) / d, p * (1 - g * g) / d
        s11.append((a.real, a.imag))
        s21.append((b.real, b.imag))
    return s11, s21


def test_line_params_recover_an_ideal_line():
    f = [1e7 * k for k in range(1, 401)]
    s11, s21 = ideal_line(f, 80.0, 260e-12)
    lp = emsim.line_params(f, s11, s21, (200e6, 1.5e9))
    assert lp["z0_ohm"] == pytest.approx(80.0, rel=1e-6)
    assert lp["td_s"] == pytest.approx(260e-12, rel=1e-6)


def test_reduce_and_pin_board():
    f = [1e7 * k for k in range(1, 401)]
    s11, s21 = ideal_line(f, 80.0, 260e-12)
    tiny = [(1e-3, 0.0)] * len(f)                    # -60 dB coupling to the other net
    result = {"runs": {"SIG": {"f": f, "s": {"SIG.near": s11, "SIG.far": s21,
                                             "OTH.near": tiny, "OTH.far": tiny}}}}
    red = emsim.reduce(result)
    row = red["SIG"]
    assert row["line"]["z0_ohm"] == pytest.approx(80.0, rel=1e-6)
    assert row["line"]["c_f"] == pytest.approx(260e-12 / 80.0, rel=1e-6)
    assert row["line"]["l_h"] == pytest.approx(260e-12 * 80.0, rel=1e-6)
    assert row["coupling_db"]["OTH"]["near"]["2e+08"] == pytest.approx(-60.0)
    assert row["s21_db"]["2e+08"] <= 0.0
    pb = emsim.pin_board(red, {"GPIO9": "SIG"}, "test")
    assert pb["pins"]["GPIO9"]["delay_s"] == pytest.approx(260e-12, rel=1e-6)
    assert pb["pins"]["GPIO9"]["c_trace"] == pytest.approx(260e-12 / 80.0, rel=1e-6)
    with pytest.raises(ValueError):
        emsim.pin_board(red, {"GPIO1": "MISSING"}, "test")


def test_merge_joins_runs_of_one_model_and_refuses_mismatches():
    f = [1e7 * k for k in range(1, 401)]
    a_s11, a_s21 = ideal_line(f, 80.0, 260e-12)
    b_s11, b_s21 = ideal_line(f, 95.0, 230e-12)
    tiny = [(1e-3, 0.0)] * len(f)
    common = {"inputs": {"sha256": "x", "nets": {"A": ["J1.1", "J2.1"], "B": ["J1.2", "J2.2"]}},
              "settings": {"res_mm": 0.15}, "ports": [{"net": "A"}, {"net": "B"}]}
    ra = dict(common, runs={"A": {"f": f, "s": {"A.near": a_s11, "A.far": a_s21,
                                                "B.near": tiny, "B.far": tiny}, "engine": "cpu"}})
    rb = dict(common, runs={"B": {"f": f, "s": {"B.near": b_s11, "B.far": b_s21,
                                                "A.near": tiny, "A.far": tiny}, "engine": "gpu"}})
    m = emsim.merge([ra, rb])
    assert sorted(m["runs"]) == ["A", "B"]
    assert [x["engines"] for x in m["merged_from"]] == [["cpu"], ["gpu"]]
    red = emsim.reduce(m)
    assert red["A"]["line"]["z0_ohm"] == pytest.approx(80.0, rel=1e-6)
    assert red["B"]["line"]["z0_ohm"] == pytest.approx(95.0, rel=1e-6)
    with pytest.raises(ValueError, match="more than one result"):
        emsim.merge([ra, ra])
    with pytest.raises(ValueError, match="settings"):
        emsim.merge([ra, dict(rb, settings={"res_mm": 0.1})])
    with pytest.raises(ValueError, match="ports"):
        emsim.merge([ra, dict(rb, ports=[{"net": "A"}])])


def test_a_board_without_stackup_or_with_inner_layers_is_refused(tmp_path):
    p = tmp_path / "no.kicad_pcb"
    p.write_text(BOARD.replace("(setup (stackup", "(setup (nostack"))
    with pytest.raises(ValueError):
        emsim.board(str(p))
    p.write_text(BOARD.replace('(layer "B.Cu" (type "copper") (thickness 0.035))))',
                               '(layer "In1.Cu" (type "copper") (thickness 0.035))'
                               '(layer "dielectric 2" (type "core") (thickness 0.2))'
                               '(layer "B.Cu" (type "copper") (thickness 0.035))))'))
    with pytest.raises(ValueError):
        emsim.board(str(p))


def test_solve_defaults_stop_late_and_leave_the_substrate_lossless():
    """A run stopped at -25 dB, or a substrate whose loss is a constant conductivity, put a
    floor under weak low-frequency coupling (docs/progress.md, 2026-12-30): the defaults
    are -50 dB and lossless, with room in the step limit to get there."""
    import inspect
    p = inspect.signature(emsim.solve).parameters
    assert p["end_criteria"].default == pytest.approx(1e-5)
    assert p["dielectric_loss"].default == "none"
    assert p["max_steps"].default >= 400000


def test_solve_refuses_an_unknown_loss_model(geo, tmp_path):
    with pytest.raises(ValueError, match="dielectric_loss"):
        emsim.solve(geo, {}, "GND", str(tmp_path), dielectric_loss="debye")
