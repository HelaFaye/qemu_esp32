"""noiserate.py: the coupled waveform, margin and rate, on closed-form couplings (no openEMS).

An ideal capacitive/inductive near-end coupling is a differentiator, S = j 2 pi f tau:
it couples tau times the edge's slope, so the peak is tau * swing * 2 / duration for
the raised-cosine edge. A delay shifts that peak in time and leaves it unchanged.
"""
import cmath
import json
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import noiserate  # noqa: E402

FMAX = 5e9
F = [FMAX * (k + 1) / 400 for k in range(400)]            # emsim.py's grid


def _s(fn):
    return [(fn(f).real, fn(f).imag) for f in F]


def test_edge_duration_gives_the_requested_10_90_rise():
    rise = 1.7e-9
    d = noiserate.edge_duration(rise)
    lo = next(u for u in (k / 100000 for k in range(100001)) if noiserate._edge_fraction(u) >= 0.1)
    hi = next(u for u in (k / 100000 for k in range(100001)) if noiserate._edge_fraction(u) >= 0.9)
    assert (hi - lo) * d == pytest.approx(rise, rel=1e-4)


def test_ifft_matches_a_direct_inverse_dft():
    x = [complex(math.cos(k), math.sin(0.3 * k * k)) for k in range(16)]
    direct = [sum(x[k] * cmath.exp(2j * math.pi * k * n / 16) for k in range(16)) / 16 for n in range(16)]
    for a, b in zip(noiserate._ifft(x), direct):
        assert abs(a - b) < 1e-12


@pytest.mark.parametrize("rise", [1e-9, 2e-9, 5e-9])
def test_differentiator_coupling_peaks_at_tau_times_the_edge_slope(rise):
    tau, swing = 20e-12, 3.3
    dt, y = noiserate.coupled_waveform(F, _s(lambda f: 2j * math.pi * f * tau), swing, rise)
    expected = tau * swing * 2 / noiserate.edge_duration(rise)
    assert max(y) == pytest.approx(expected, rel=1e-3)
    assert abs(min(y)) < 1e-3 * expected                   # a rising edge couples one sign
    assert abs(y[-1]) < 1e-3 * expected                    # and returns to zero


def test_accuracy_holds_at_the_band_limit():
    # The fastest accepted edge (duration = 8 / fmax): peak and wrong-sign undershoot
    # within 0.1 %, the accuracy coupled_waveform's docstring states.
    tau, swing = 20e-12, 1.0
    rise = 8.0 / FMAX / noiserate.edge_duration(1.0)
    _, y = noiserate.coupled_waveform(F, _s(lambda f: 2j * math.pi * f * tau), swing, rise)
    expected = tau * swing * 2 / noiserate.edge_duration(rise)
    assert max(y) == pytest.approx(expected, rel=1e-3)
    assert abs(min(y)) < 1e-3 * expected
    with pytest.raises(ValueError, match="too fast"):
        noiserate.coupled_waveform(F, _s(lambda f: 0j), swing, rise * 0.98)


def test_a_delay_shifts_the_peak_and_keeps_it():
    tau, swing, rise, delay = 20e-12, 3.3, 2e-9, 7e-9
    dt, y0 = noiserate.coupled_waveform(F, _s(lambda f: 2j * math.pi * f * tau), swing, rise)
    _, y1 = noiserate.coupled_waveform(
        F, _s(lambda f: 2j * math.pi * f * tau * cmath.exp(-2j * math.pi * f * delay)), swing, rise)
    assert max(y1) == pytest.approx(max(y0), rel=1e-3)
    assert (y1.index(max(y1)) - y0.index(max(y0))) * dt == pytest.approx(delay, abs=dt)


def test_an_irregular_grid_is_interpolated_to_the_same_answer():
    tau, swing, rise = 20e-12, 3.3, 2e-9
    f = [FMAX * (k + 1) / 400 for k in range(400) if k % 7 != 3]
    s = [(0.0, 2 * math.pi * x * tau) for x in f]
    _, y = noiserate.coupled_waveform(f, s, swing, rise)
    assert max(y) == pytest.approx(tau * swing * 2 / noiserate.edge_duration(rise), rel=2e-2)


def test_an_edge_too_fast_for_the_band_is_refused():
    with pytest.raises(ValueError, match="too fast"):
        noiserate.coupled_waveform(F, _s(lambda f: 0j), 3.3, 0.2e-9)


def test_margin_and_time_over():
    m = noiserate.margin(1e-10, [0.0, 0.5, 1.2, 1.5, 1.1, 0.2], 1.0)
    assert m["peak_v"] == 1.5 and m["exceeds"]
    assert m["margin_ratio"] == pytest.approx(1 / 1.5)
    assert m["t_over_s"] == pytest.approx(3e-10)


def test_rate_is_zero_within_margin_and_poisson_beyond():
    assert noiserate.bit_error_rate(1e7, 0.0, 5e-9) == 0.0
    assert noiserate.bit_error_rate(1e7, 1e-9, 5e-9) == pytest.approx(1 - math.exp(-1e7 * 6e-9))


def _result():
    tau = 40e-12
    strong = _s(lambda f: 2j * math.pi * f * tau)
    weak = _s(lambda f: 2j * math.pi * f * tau / 20)
    zero = _s(lambda f: 0j)
    return {"inputs": {"board": "synthetic", "sha256": "0" * 64},
            "settings": {"port_impedance_ohm": 50},
            "runs": {"CLK": {"f": F, "s": {"CLK.near": zero, "CLK.far": zero,
                                           "MISO.near": strong, "MISO.far": weak}},
                     "MISO": {"f": F, "s": {"MISO.near": zero, "MISO.far": zero,
                                            "CLK.near": weak, "CLK.far": weak}}}}


def test_analysis_reports_both_ends_and_rates_only_with_inputs():
    plain = noiserate.analyse(_result(), 3.3, 1e-9, 0.1)
    assert "ber" not in plain["victims"]["MISO"]
    assert set(plain["victims"]["MISO"]["aggressors"]["CLK"]) == {"near", "far"}

    res = noiserate.analyse(_result(), 3.3, 1e-9, 0.1, receivers={"MISO": "near"},
                            edges={"CLK": 40e6}, window=5e-9)
    near = res["victims"]["MISO"]["aggressors"]["CLK"]["near"]
    assert near["exceeds"]
    expected = 1 - math.exp(-40e6 * (near["t_over_s"] + 5e-9))
    assert res["victims"]["MISO"]["ber"] == pytest.approx(expected)
    assert res["victims"]["MISO"]["nack"] == res["victims"]["MISO"]["ber"]
    assert "ber" not in res["victims"]["CLK"]           # no edge rate given for MISO
    assert any("50 ohm" in c for c in res["caveats"])
    calls = noiserate.bus_noise_args(res, {"MISO": "sd"})
    assert calls == ["bus_noise('noise_sd', 'sd', ber=%.3g, nack=%.3g)"
                     % (res["victims"]["MISO"]["ber"], res["victims"]["MISO"]["ber"])]


def test_command_line(tmp_path, capsys):
    path = tmp_path / "result.json"
    path.write_text(json.dumps(_result()))
    out = tmp_path / "rates.json"
    assert noiserate.main([str(path), "--swing", "3.3", "--rise", "1e-9", "--margin", "0.1",
                           "--receiver", "MISO=near", "--edges", "CLK=40e6", "--window", "5e-9",
                           "--device", "MISO=sd", "--json", str(out)]) == 0
    text = capsys.readouterr().out
    assert "MISO" in text and "EXCEEDS" in text and "bus_noise('noise_sd'" in text
    assert json.loads(out.read_text())["victims"]["MISO"]["ber"] > 0
