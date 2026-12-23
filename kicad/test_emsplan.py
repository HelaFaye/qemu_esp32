"""Tests for emsplan.py and emsim.py's run timing (no openEMS needed).

The laptop figures are the AllTheFish daughterboard measurements of 2026-12-23 (Ryzen 7
7730U APU, 1,589,520 cells): SP2_CLK 80,745 steps and SP2_GC_OUT 86,128 steps; AVX2 alone
299 s for SP2_CLK, GPU alone 537.9 s for SP2_CLK; run together, SP2_CLK on AVX2 took 490.8 s
and SP2_GC_OUT on the GPU 670.7 s.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import emsim  # noqa: E402
import emsplan  # noqa: E402

CELLS = 1589520
W_CLK = CELLS * 80745
W_GCOUT = CELLS * 86128
CPU_ALONE = W_CLK / 299.0 / 1e6
GPU_ALONE = W_CLK / 537.9 / 1e6
CPU_WITH = W_CLK / 490.76 / 1e6                                  # ran alongside the GPU throughout
GPU_WITH = (W_GCOUT - GPU_ALONE * 1e6 * (670.73 - 490.76)) / 490.76 / 1e6

LAPTOP = {"devices": {
    "laptop-avx2": {"alone": CPU_ALONE, "with": {"laptop-gpu": CPU_WITH}, "overhead_s": 0.0},
    "laptop-gpu": {"alone": GPU_ALONE, "with": {"laptop-avx2": GPU_WITH}, "overhead_s": 0.0}}}

STATS = """1589520	% number of cells
1.42e-13	% timestep (s)
80745	% number of iterations
1.15e-08	% total numerical time (s)
298.883	% simulation time (s)
429410000.0	% speed (cells/s)
"""


def result(net, device, alongside, steps, solve_s, wall_s=None):
    t = {"engine": "x", "device": device, "alongside": alongside, "steps": steps,
         "cells": CELLS, "solve_s": solve_s, "wall_s": wall_s or solve_s + 1.0,
         "mcells_per_s": CELLS * steps / solve_s / 1e6}
    return {"runs": {net: {"f": [], "s": {}, "timing": t}}}


def test_parse_stats_reads_openems_statistics_file():
    t = emsim.parse_stats(STATS)
    assert (t["cells"], t["steps"], t["solve_s"]) == (1589520, 80745, 298.883)
    assert t["mcells_per_s"] == pytest.approx(429.41)
    assert t["timestep_s"] == pytest.approx(1.42e-13)
    assert emsim.parse_stats("") == {}


def test_run_timing_takes_device_and_alongside_from_the_environment(monkeypatch):
    monkeypatch.setenv("OPENEMS_ENGINE", "cpu")
    monkeypatch.setenv("EMSIM_DEVICE", "laptop-avx2")
    monkeypatch.setenv("EMSIM_ALONGSIDE", "laptop-gpu,other")
    t = emsim.run_timing(STATS, 300.4)
    assert (t["engine"], t["device"], t["alongside"]) == ("cpu", "laptop-avx2", ["laptop-gpu", "other"])
    assert t["wall_s"] == 300.4 and t["steps"] == 80745
    monkeypatch.delenv("EMSIM_DEVICE")
    monkeypatch.delenv("EMSIM_ALONGSIDE")
    t = emsim.run_timing(STATS, 1.0, max_steps=80745)
    assert t["device"] == "cpu" and t["alongside"] == []
    assert t["hit_step_limit"]
    assert "hit_step_limit" not in emsim.run_timing(STATS, 1.0, max_steps=120000)


def test_profile_takes_medians_alone_and_alongside():
    rs = [result("A", "cpu", [], 80000, 300.0), result("B", "cpu", [], 80000, 320.0),
          result("C", "cpu", [], 80000, 310.0), result("D", "cpu", ["gpu"], 80000, 500.0)]
    prof = emsplan.build_profile(rs)
    d = prof["devices"]["cpu"]
    assert d["alone"] == pytest.approx(CELLS * 80000 / 310.0 / 1e6)
    assert d["with"]["gpu"] == pytest.approx(CELLS * 80000 / 500.0 / 1e6)
    assert d["runs"] == 4 and d["overhead_s"] == pytest.approx(1.0)


def test_simulation_reproduces_the_laptop_runs():
    work = {"SP2_CLK": W_CLK, "SP2_GC_OUT": W_GCOUT}
    both = emsplan.simulate({"laptop-avx2": ["SP2_CLK"], "laptop-gpu": ["SP2_GC_OUT"]}, work, LAPTOP)
    assert both == pytest.approx(670.73, rel=0.01)
    seq = emsplan.simulate({"laptop-avx2": ["SP2_CLK", "SP2_GC_OUT"]}, work, LAPTOP)
    assert seq == pytest.approx(299.0 + 299.0 * 86128 / 80745, rel=0.01)     # 616 s measured, wall


def test_the_laptop_apu_is_told_to_use_avx2_alone():
    work = {"SP2_CLK": W_CLK, "SP2_GC_OUT": W_GCOUT, "SP2_GC_IN": CELLS * 82283,
            "SP2_CS": CELLS * 85000, "SP2_INT": CELLS * 84000}
    res = emsplan.plan(work, LAPTOP)
    assert res["best_single"] == "laptop-avx2"
    assert res["recommendation"] == "single device"
    assert list(res["assignment"]) == ["laptop-avx2"]
    assert res["gain_of_split"] < 0.10


def test_devices_with_their_own_memory_are_told_to_split():
    prof = {"devices": {"box-cpu": {"alone": 400.0, "with": {"box-gpu": 400.0}},
                        "box-gpu": {"alone": 1200.0, "with": {"box-cpu": 1200.0}}}}
    work = {n: 1e11 for n in ("A", "B", "C", "D")}
    res = emsplan.plan(work, prof)
    assert res["recommendation"] == "split"
    assert res["best_single"] == "box-gpu"
    assert sorted(len(v) for v in res["assignment"].values()) == [1, 3]   # 1 on the CPU, 3 on the GPU
    assert res["predicted_s"] == pytest.approx(250.0, rel=0.01)           # 3e11 / 1.2e9
    assert res["single_device_s"]["box-gpu"] == pytest.approx(333.3, rel=0.01)


def test_an_unmeasured_pairing_is_refused_unless_assumed_independent():
    prof = {"devices": {"a": {"alone": 100.0}, "b": {"alone": 100.0}}}
    with pytest.raises(emsplan.PlanError, match="alongside"):
        emsplan.simulate({"a": ["X"], "b": ["Y"]}, {"X": 1e10, "Y": 1e10}, prof)
    assert emsplan.simulate({"a": ["X"], "b": ["Y"]}, {"X": 1e10, "Y": 1e10}, prof,
                            assume_independent=True) == pytest.approx(100.0)
    res = emsplan.plan({"X": 1e10, "Y": 1e10}, prof)          # pairs unmeasured: single device
    assert res["recommendation"] == "single device"


def test_overhead_is_paid_per_run():
    prof = {"devices": {"a": {"alone": 100.0, "overhead_s": 5.0}}}
    assert emsplan.simulate({"a": ["X", "Y"]}, {"X": 1e10, "Y": 1e10}, prof) == pytest.approx(210.0)


def test_cli_profile_and_plan(tmp_path, capsys):
    import json
    paths = []
    for i, (dev, along, s) in enumerate((("cpu", [], 300.0), ("cpu", ["gpu"], 480.0),
                                         ("gpu", [], 540.0), ("gpu", ["cpu"], 690.0))):
        p = tmp_path / ("r%d.json" % i)
        p.write_text(json.dumps(result("N%d" % i, dev, along, 80745, s)))
        paths.append(str(p))
    prof = tmp_path / "profile.json"
    assert emsplan.main(["profile"] + paths + ["--out", str(prof)]) == 0
    assert emsplan.main(["plan", "--profile", str(prof), "--nets", "A,B,C", "--cells", "1.6e6",
                         "--steps", "80000"]) == 0
    out = capsys.readouterr().out
    assert "recommendation: single device" in out and "cpu: --excite" in out
