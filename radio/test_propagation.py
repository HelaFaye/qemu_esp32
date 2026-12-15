"""The path loss and fading models (propagation.py) and the environment using them.

The reference values are circuitRF's (testdata/propagation/reference/reference.csv at
521fa9ce, written by its independent propagation_reference.py): python3 -m pytest radio/
"""
import math
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import propagation as p  # noqa: E402
from environment import Environment  # noqa: E402

D3 = lambda d, h1=2.0, h2=1.5: math.hypot(d, h1 - h2)     # noqa: E731


@pytest.mark.parametrize("got, ref", [
    (lambda: p.free_space_db(2.4e9, 100.0), 80.0520080561155),
    (lambda: p.log_distance_db(2.4e9, 50.0, 3.5), 99.51595820787615),
    (lambda: p.two_ray_db(0.9e9, 1000.0, 30.0, 1.5, 15, 0.005, "vertical"), 88.99375985487853),
    (lambda: p.two_ray_db(0.9e9, 1000.0, 30.0, 1.5, 15, 0.005, "horizontal"), 88.08417643549257),
    (lambda: p.p1238_db(2.4e9, D3(10), "office", True)[0], 56.78636403009923),
    (lambda: p.p1238_db(28e9, D3(50), "corridor", False)[0], 112.60978375578208),
    (lambda: p.p1238_db(5.8e9, D3(30), "industrial", False)[0], 81.40112848156596),
    (lambda: p.p1238_db(60e9, D3(10), "conference", True)[0], 85.73123105763457),
])
def test_reference_values(got, ref):
    assert got() == pytest.approx(ref, abs=1e-9)


def test_p1238_sigma_and_floors():
    loss0, sigma = p.p1238_db(2.4e9, 10, "office", True)
    assert sigma == 3.68
    assert p.p1238_db(2.4e9, 10, "office", True, floors=1)[0] == pytest.approx(loss0 + 14)
    assert p.p1238_floor_loss_db("office", 0.9e9, 3) == 24          # Table 5, 900 MHz
    assert p.p1238_floor_loss_db("house", 2.4e9, 1) == 5
    assert p.p1238_floor_loss_db("office", 2.4e9, 2) is None         # Table 5 gives none
    with pytest.raises(p.Refusal, match="state floor_loss_db"):
        p.p1238_db(2.4e9, 10, "office", True, floors=2)
    assert p.p1238_db(2.4e9, 10, "office", True, floors=2, floor_loss_db=25)[0] == pytest.approx(loss0 + 25)
    with pytest.raises(p.Refusal, match="apartment and for a house"):
        p.p1238_db(2.4e9, 20, "office", True, floors=1, building="residential")


@pytest.mark.parametrize("call, words", [
    (lambda: p.p1238_db(0.29e9, 10, "office", True), "between 0.3 and 294"),
    (lambda: p.p1238_db(2.4e9, 1.99, "office", True), "between 2 and 27"),
    (lambda: p.p1238_db(2.4e9, 30.01, "office", False), "between 4 and 30"),
    (lambda: p.p1238_db(0.5e9, 10, "corridor", False), "between 0.625 and 159"),
    (lambda: p.p1238_db(2.4e9, 10, "kitchen", True), "office, corridor"),
    (lambda: p.two_ray_db(0.9e9, 100, 0, 1.5), "transmit height"),
    (lambda: p.two_ray_db(0.9e9, 100, 1, 1.5, eps_r=0.5), "permittivity"),
    (lambda: p.fading_db(random.Random(1), "rician"), "needs k_db"),
])
def test_refusals(call, words):
    with pytest.raises(p.Refusal, match=words):
        call()


def test_fading_statistics():
    rng = random.Random(7)
    for kind, k_db in (("rayleigh", None), ("rician", 0.0), ("rician", 10.0)):
        lin = [10 ** (p.fading_db(rng, kind, k_db) / 10) for _ in range(40000)]
        assert sum(lin) / len(lin) == pytest.approx(1.0, abs=0.03)      # mean power 1
    rayleigh = sorted(p.fading_db(rng, "rayleigh") for _ in range(20000))
    rician = sorted(p.fading_db(rng, "rician", 10.0) for _ in range(20000))
    # Deep fades: 1 % of Rayleigh packets are 20 dB down (1 - exp(-0.01) = 0.995 %)
    assert rayleigh[200] == pytest.approx(-20.0, abs=1.0)
    assert rician[200] > -8.0          # a strong direct path: 1 % about 6-7 dB down, not 20
    assert p.fading_db(rng, None) == 0.0


@pytest.mark.parametrize("kind,k_db,below_db,expected", [
    ("rayleigh", None, -10.0, 0.0952),       # 1 - exp(-0.1)
    ("rician", 10.0, -3.0, 0.0999),          # the Rician CDF, integrated numerically
])
def test_fading_matches_the_sdr_model(kind, k_db, below_db, expected):
    # The same closed-form points the QEMU SDR model's fading is checked against
    # (esp32s3-sdr-test, fading-distribution), so the air hub's per-packet fading and the
    # SDR's fading over time are the same distribution
    rng = random.Random(11)
    n = 40000
    below = sum(p.fading_db(rng, kind, k_db) < below_db for _ in range(n))
    assert below / n == pytest.approx(expected, abs=0.006)          # about 4 sigma


def environment(path_loss, nodes, **extra):
    cfg = {"path_loss": path_loss, "nodes": nodes, "noise_figure_db": 6.0, **extra}
    return Environment(cfg, random.Random(1))


def test_environment_uses_p1238_and_its_sigma():
    nodes = {"0": {"pos": [0, 0, 2.0]}, "1": {"pos": [10, 0, 1.5]},
             "2": {"pos": [10, 0, 1.5], "floor": 1}}
    e = environment({"model": "itu_p1238", "environment": "office", "nlos": []}, nodes)
    loss, sigma = e.loss("0", "1", 2.4e9)
    assert loss == pytest.approx(56.78636403009923, abs=1e-9)
    assert sigma == 3.68                                           # the row's, none given
    assert e.loss("0", "2", 2.4e9)[0] == pytest.approx(loss + 14)  # a floor between
    e = environment({"model": "itu_p1238", "nlos": ["1-0"]}, nodes, shadowing_db=0.0)
    assert e.loss("0", "1", 2.4e9)[1] == 0.0                         # stated
    assert e.loss("0", "1", 2.4e9)[0] == pytest.approx(p.p1238_db(2.4e9, D3(10), "office", False)[0])


def test_environment_refuses_at_start_up_and_loses_later():
    nodes = {"0": {"pos": [0, 0, 1]}, "1": {"pos": [100, 0, 1]}}         # beyond P.1238's 27 m
    with pytest.raises(p.Refusal, match="between 2 and 27"):
        environment({"model": "itu_p1238"}, nodes, freq_mhz=2400)
    e = environment({"model": "itu_p1238"}, nodes)                      # no frequency: later
    r = e.reception("0", "1", 14, 2.4e9, 125e3, 7)
    assert r.lost
    with pytest.raises(p.Refusal, match="the model must be"):
        environment({"model": "hata"}, nodes)


def test_environment_default_is_unchanged_and_two_ray():
    nodes = {"0": {"pos": [0, 0, 30.0]}, "1": {"pos": [1000, 0, 1.5]}}
    e = Environment({"path_loss_exponent": 2.7, "nodes": nodes}, random.Random(1))
    d = math.dist([0, 0, 30.0], [1000, 0, 1.5])
    assert e.loss("0", "1", 868e6)[0] == pytest.approx(p.free_space_db(868e6, 1) + 27 * math.log10(d))
    e = environment({"model": "two_ray", "eps_r": 15, "sigma": 0.005}, nodes)
    assert e.loss("0", "1", 0.9e9)[0] == pytest.approx(88.99375985487853, abs=1e-9)
