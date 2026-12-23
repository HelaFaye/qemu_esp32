"""pinsim.py: a pin's analog edges at the analyzer's threshold, from its drive and pulls."""
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from capture import Capture, read_vcd  # noqa: E402
from pinsim import Board, crossing, simulate, simulate_pin, thevenin  # noqa: E402

VDD, TH, C = 3.3, 1.4, 15e-12
# Driven low against the 45 kOhm pull-up, a pin settles a little above 0 V
V0_PULLED = VDD * 40.0 / (40.0 + 45e3)


def rise(tau, v0=V0_PULLED):
    """The time to the threshold, relaxing from v0 up to VDD"""
    return tau * math.log((VDD - v0) / (VDD - TH))


def cap(level, oe=None, pull=None, dur=100e-6):
    ch = {"GPIO1": level}
    if oe is not None:
        ch["GPIO1.oe"] = oe
    if pull is not None:
        ch["GPIO1.pull"] = pull
    return Capture(list(ch), ch, dur)


def board(**pin):
    return Board({"pins": {"GPIO1": pin}} if pin else None)


def test_thevenin_and_crossing():
    vt, rt = thevenin(1, 1, 2, Board().pin("GPIO1"))
    assert (vt, rt) == (pytest.approx(VDD), 40.0)
    vt, rt = thevenin(1, 0, 1, Board(dict(pins={"GPIO1": {"r_up": 4700}})).pin("GPIO1"))
    assert rt == pytest.approx(1 / (1 / 45e3 + 1 / 4700)) and vt == pytest.approx(VDD)
    assert thevenin(0, 0, 2, Board().pin("GPIO1")) == (None, None)       # floating
    tau = 1e-6
    assert crossing(0, VDD, tau, TH) == pytest.approx(tau * math.log(VDD / (VDD - TH)))
    assert crossing(VDD, VDD, tau, TH) is None
    assert crossing(0, 1.0, tau, TH) is None                               # never gets there


def test_driven_edges_are_nearly_on_time():
    # Push-pull high at 10 us, low at 20 us: late by 40 Ohm x 15 pF x ln(...)
    out = simulate_pin(cap([(0, 0), (10e-6, 1), (20e-6, 0)], [(0, 1)], [(0, 2)]), "GPIO1", Board())
    tau = 40 * C
    assert out[1][0] - 10e-6 == pytest.approx(tau * math.log(VDD / (VDD - TH)), rel=1e-9)
    assert out[2][0] - 20e-6 == pytest.approx(tau * math.log(VDD / TH), rel=1e-9)
    assert out[1][0] - 10e-6 < 1e-9


def test_open_drain_with_the_internal_pull_up_is_slow():
    # Open drain: driven low until 10 us, then released to the internal pull-up
    c = cap([(0, 0), (10e-6, 1)], [(0, 1), (10e-6, 0)], [(0, 1)])
    out = simulate_pin(c, "GPIO1", Board())
    tau = 1 / (1 / 45e3) * C                 # 45 kOhm x 15 pF = 675 ns
    assert out[1][1] == 1
    assert out[1][0] - 10e-6 == pytest.approx(rise(tau), rel=1e-9)
    # with the board's 4.7 kOhm too: about ten times faster
    fast = simulate_pin(c, "GPIO1", board(r_up=4700))
    assert (fast[1][0] - 10e-6) < (out[1][0] - 10e-6) / 8


def test_a_release_too_short_never_reaches_the_threshold():
    # Released for 100 ns only: the pull-up can't get it to 1.4 V
    c = cap([(0, 0), (10e-6, 1), (10.1e-6, 0)], [(0, 1), (10e-6, 0), (10.1e-6, 1)], [(0, 1)])
    out = simulate_pin(c, "GPIO1", Board())
    assert out == [(0.0, 0)]


def test_hysteresis_and_floating():
    # A floating pin keeps its level; hysteresis moves the crossings apart
    c = cap([(0, 1), (10e-6, 0)], [(0, 0)], [(0, 1), (10e-6, 2)])
    assert simulate_pin(c, "GPIO1", Board()) == [(0.0, 1)]     # pulled up, then floats high
    h = Board({"hysteresis": 0.4})
    up = cap([(0, 0), (10e-6, 1)], [(0, 1), (10e-6, 0)], [(0, 1)])
    t_h = simulate_pin(up, "GPIO1", h)[1][0] - 10e-6
    t_0 = simulate_pin(up, "GPIO1", Board())[1][0] - 10e-6
    assert t_h > t_0                                             # rises to 1.6 V, not 1.4


def test_without_drive_wires_it_is_taken_as_driven():
    out = simulate(cap([(0, 0), (10e-6, 1)]), Board())
    assert out.names == ["GPIO1"]
    assert out.changes["GPIO1"][1][0] == pytest.approx(10e-6, abs=1e-9)


def test_reads_the_emulators_drive_wires(tmp_path):
    # As the GPIO model writes them with la-drive: two-character ids, z for no pull
    vcd = tmp_path / "d.vcd"
    vcd.write_text("""$timescale 1 ns $end
$var wire 1 " GPIO1 $end
$var wire 1 "~ GPIO1.oe $end
$var wire 1 "^ GPIO1.pull $end
$enddefinitions $end
#0
$dumpvars
0"
1"~
z"^
$end
#1000
1"^
#10000
0"~
1"
#200000
""")
    c = read_vcd(str(vcd))
    assert c.changes["GPIO1.pull"] == [(0.0, 2), (pytest.approx(1e-6), 1)]
    out = simulate(c, Board())
    assert out.names == ["GPIO1"]
    tau = 45e3 * C
    assert out.changes["GPIO1"][1][0] == pytest.approx(10e-6 + rise(tau), rel=1e-9)


def test_trace_capacitance_adds_to_the_pin():
    # rfcheck's per-pin c_trace: the same release, 15 + 5 pF, a third slower
    c = cap([(0, 0), (10e-6, 1)], [(0, 1), (10e-6, 0)], [(0, 1)])
    base = simulate_pin(c, "GPIO1", Board())[1][0] - 10e-6
    more = simulate_pin(c, "GPIO1", board(c_trace=5e-12))[1][0] - 10e-6
    assert more == pytest.approx(base * 20 / 15, rel=1e-9)


def test_line_delay_shifts_every_edge_after_the_first():
    c = cap([(0, 0), (10e-6, 1), (20e-6, 0)], [(0, 1)], [(0, 2)])
    plain = simulate_pin(c, "GPIO1", Board())
    late = simulate_pin(c, "GPIO1", board(delay_s=260e-12))
    assert late[0] == plain[0]
    for a, b in zip(plain[1:], late[1:]):
        assert b[0] - a[0] == pytest.approx(260e-12) and b[1] == a[1]


def test_board_files_merge_pin_by_pin(tmp_path):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text('{"threshold": 1.5, "pins": {"GPIO9": {"r_up": 4700}}}')
    b.write_text('{"pins": {"GPIO9": {"c_trace": 2e-12}, "GPIO10": {"c_trace": 1e-12}}}')
    p = Board.load("%s,%s" % (a, b)).pin("GPIO9")
    assert (p["threshold"], p["r_up"], p["c_trace"], p["c_pin"]) == (1.5, 4700, 2e-12, 15e-12)
    assert Board.load(None).pin("GPIO9")["c_trace"] == 0.0
