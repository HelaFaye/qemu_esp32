#!/usr/bin/env python3
"""Bus-noise inputs from a board's solved coupling: margin first, then an explicit rate.

emsim.py solves chosen nets of a KiCad board in openEMS and keeps, for each driven net,
the transfer to every port. This turns that into what the emulator's EMI model needs:

1. The coupled waveform. The aggressor is driven with a smooth edge: a raised-cosine
   derivative, so its spectrum falls as 1/f^3 and the solved band holds it. Swing and
   10-90 % rise time are inputs. For each victim end, the waveform is the inverse
   transform of the solved transfer times the edge's spectrum. It assumes no DC path
   between nets, so S(0) = 0.
2. The margin. The peak coupled voltage at the receiving end against the receiver's
   noise margin, a datasheet input (VIL - VOL or VOH - VIH). Out: the peak, the margin
   ratio, and how long the waveform stays beyond the margin.
3. An explicit rate, only from inputs given: the aggressor's edge rate (edges a second,
   both directions) and the receiver's sampling window. Edges are taken as random
   arrivals (Poisson), so a bit is hit with probability
   1 - exp(-edge_rate * (t_over + window)). Several aggressors combine as independent:
   1 - prod(1 - ber_i). A synchronous aggressor locked to the victim's clock is not
   random, and then this is only an estimate.

What it does not know, and says so: every port in the solve is a 50 ohm load, and only
each net's first end is driven. A real CMOS driver (tens of ohms) into a high-impedance
input couples differently, and the saved half S-matrix cannot be renormalised to it. Every
result is a derived value for that geometry, port choice and edge, not a measurement.

    kicad/noiserate.py result.json --swing 3.3 --rise 2e-9 --margin 0.8
    kicad/noiserate.py result.json --swing 3.3 --rise 2e-9 --margin 0.8 \\
        --receiver SP2_MISO=far --edges SP2_CLK=40e6 --window 5e-9 \\
        --device SP2_MISO=sd --json rates.json

result.json is emsim.py's --out (it keeps the raw S-parameters). Tests:
kicad/test_noiserate.py, which checks the transform on closed-form couplings without
openEMS.
"""
import argparse
import cmath
import json
import math
import sys


# ------------------------------------------------------------------------- the edge


def _edge_fraction(u):
    """The raised-cosine edge's rise at u = t / duration in [0, 1]: from 0 to 1."""
    return u - math.sin(2 * math.pi * u) / (2 * math.pi)


def edge_duration(rise_10_90):
    """The edge's full 0-100 % duration for a given 10-90 % rise time."""
    def solve(target):
        lo, hi = 0.0, 1.0
        for _ in range(80):
            mid = (lo + hi) / 2
            if _edge_fraction(mid) < target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2
    return rise_10_90 / (solve(0.9) - solve(0.1))


def edge_spectrum(f, duration):
    """Spectrum of the edge's derivative (a raised-cosine pulse of unit area over the
    duration), so the edge itself is its integral."""
    u = f * duration
    if abs(u) < 1e-12:
        mag = 1.0
    elif abs(abs(u) - 1.0) < 1e-9:
        mag = 0.5
    else:
        mag = math.sin(math.pi * u) / (math.pi * u) / (1.0 - u * u)
    return mag * cmath.exp(-1j * math.pi * u)


# ------------------------------------------------------------------- the transform


def _ifft(values):
    """Inverse DFT (with 1/N) of a power-of-two list, iterative radix-2."""
    n = len(values)
    if n & (n - 1):
        raise ValueError("length must be a power of two")
    a = list(values)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    size = 2
    while size <= n:
        w_step = cmath.exp(2j * math.pi / size)
        for start in range(0, n, size):
            w = 1.0
            for k in range(size // 2):
                u, v = a[start + k], a[start + k + size // 2] * w
                a[start + k], a[start + k + size // 2] = u + v, u - v
                w *= w_step
        size *= 2
    return [x / n for x in a]


def _uniform(f, s):
    """The transfer on a uniform grid k * df, k = 0..M, with S(0) = 0. emsim.py solves at
    fmax * (k + 1) / n, which is already that grid; anything else is interpolated
    linearly in real and imaginary part."""
    df = f[0]
    m = len(f)
    if all(abs(f[k] - df * (k + 1)) <= 1e-6 * df for k in range(m)):
        return df, [0j] + [complex(re, im) for re, im in s]
    df = min(f[k + 1] - f[k] for k in range(m - 1))
    m = int(math.floor(f[-1] / df + 1e-9))
    out = [0j]
    vals = [complex(re, im) for re, im in s]
    for k in range(1, m + 1):
        fk = k * df
        if fk <= f[0]:
            out.append(vals[0] * fk / f[0])
            continue
        i = max(i for i in range(len(f)) if f[i] <= fk)
        if i == len(f) - 1:
            out.append(vals[-1])
            continue
        w = (fk - f[i]) / (f[i + 1] - f[i])
        out.append(vals[i] * (1 - w) + vals[i + 1] * w)
    return df, out


def coupled_waveform(f, s, swing, rise_10_90):
    """The voltage at a victim port, terminated in the solve's 50 ohm, when the aggressor
    launches an incident edge of `swing` volts with that 10-90 % rise. Returns (dt, samples).
    Refuses an edge too fast for the solved band: its duration must be at least 8 / fmax,
    which keeps the band-truncation error under 0.1 % of the peak on a differentiating
    (capacitive or inductive) coupling, the worst case (test_noiserate.py)."""
    duration = edge_duration(rise_10_90)
    if duration * f[-1] < 8.0 * (1 - 1e-9):
        raise ValueError("edge too fast for the solved band: its %.3g s duration needs fmax "
                         ">= %.3g Hz, the solve reached %.3g Hz"
                         % (duration, 8.0 / duration, f[-1]))
    df, sk = _uniform(f, s)
    n = 1
    while n < 16 * len(sk):          # zero-padded: dt = 1 / (n * df), about 10 ps at 5 GHz
        n *= 2
    spec = [0j] * n
    for k, v in enumerate(sk):
        spec[k] = v * swing * edge_spectrum(k * df, duration)
    for k in range(1, len(sk)):
        spec[n - k] = spec[k].conjugate()
    derivative = _ifft(spec)                      # y'(t) * dt, with dt * n * df = 1
    y, acc, prev = [], 0.0, 0.0
    for d in derivative:                          # trapezoidal integral of y'
        acc += (prev + d.real) / 2
        prev = d.real
        y.append(acc)
    return 1.0 / (n * df), y


def margin(dt, y, noise_margin):
    """Peak |coupled voltage|, the margin ratio and the time beyond the margin."""
    peak = max(abs(v) for v in y)
    over = sum(dt for v in y if abs(v) > noise_margin)
    return {"peak_v": peak, "noise_margin_v": noise_margin,
            "margin_ratio": noise_margin / peak if peak > 0 else math.inf,
            "exceeds": peak > noise_margin, "t_over_s": over}


def bit_error_rate(edge_rate, t_over, window):
    """Probability that a sampling window is hit by an over-margin interval, for edges
    arriving at random at edge_rate a second."""
    if t_over <= 0:
        return 0.0
    return 1.0 - math.exp(-edge_rate * (t_over + window))


# ------------------------------------------------------------------- the analysis


def analyse(result, swing, rise, noise_margin, receivers=None, edges=None, window=None,
            victims=None, aggressors=None):
    """Per victim net, each aggressor's coupling at both ends; with edges and window, the
    rate at the receiving end. receivers: {victim: "near" | "far"} (default "far")."""
    receivers = receivers or {}
    edges = edges or {}
    out = {"inputs": {"board": result.get("inputs", {}).get("board"),
                      "sha256": result.get("inputs", {}).get("sha256"),
                      "swing_v": swing, "rise_10_90_s": rise,
                      "edge_duration_s": edge_duration(rise), "noise_margin_v": noise_margin,
                      "edge_rates_per_s": edges, "window_s": window,
                      "port_impedance_ohm": result.get("settings", {}).get("port_impedance_ohm", 50)},
           "caveats": [
               "Every port is a 50 ohm load and only each net's first end is driven; real "
               "CMOS drivers and inputs couple differently.",
               "Derived values for this geometry, port choice and edge, not measurements.",
               "Rates assume aggressor edges arrive at random (Poisson) and aggressors are "
               "independent."],
           "victims": {}}
    for agg, run in sorted(result["runs"].items()):
        if aggressors and agg not in aggressors:
            continue
        nets = sorted({k.rsplit(".", 1)[0] for k in run["s"]} - {agg})
        for victim in nets:
            if victims and victim not in victims:
                continue
            row = out["victims"].setdefault(victim, {"receiver": receivers.get(victim, "far"),
                                                     "aggressors": {}})
            pair = {}
            for end in ("near", "far"):
                key = "%s.%s" % (victim, end)
                if key not in run["s"]:
                    continue
                dt, y = coupled_waveform(run["f"], run["s"][key], swing, rise)
                pair[end] = margin(dt, y, noise_margin)
            recv = pair.get(row["receiver"])
            if recv is not None and agg in edges and window is not None:
                pair["ber"] = bit_error_rate(edges[agg], recv["t_over_s"], window)
            row["aggressors"][agg] = pair
    for victim, row in out["victims"].items():
        bers = [p["ber"] for p in row["aggressors"].values() if "ber" in p]
        if bers:
            survive = 1.0
            for b in bers:
                survive *= 1.0 - b
            row["ber"] = 1.0 - survive
            row["nack"] = row["ber"]          # I2C: the address ACK is one bit
    return out


def bus_noise_args(analysis, devices):
    """firmware/boards.py bus_noise() calls for victims mapped to a device: {net: device}."""
    calls = []
    for net, device in sorted(devices.items()):
        row = analysis["victims"].get(net)
        if row and "ber" in row:
            calls.append("bus_noise(%r, %r, ber=%.3g, nack=%.3g)"
                         % ("noise_" + device, device, row["ber"], row["nack"]))
    return calls


def _pairs(specs, convert=str):
    out = {}
    for spec in specs:
        for item in spec.split(","):
            if item:
                k, v = item.split("=", 1)
                out[k] = convert(v)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("result", help="emsim.py --out JSON (with raw S-parameters)")
    ap.add_argument("--swing", type=float, required=True, help="aggressor swing, V")
    ap.add_argument("--rise", type=float, required=True, help="aggressor 10-90 %% rise, s")
    ap.add_argument("--margin", type=float, required=True,
                    help="receiver noise margin, V (datasheet VIL - VOL or VOH - VIH)")
    ap.add_argument("--receiver", action="append", default=[],
                    help="VICTIM=near|far, where its receiver is (default far)")
    ap.add_argument("--edges", action="append", default=[],
                    help="AGGRESSOR=EDGES_PER_SECOND, both directions (repeat or comma-separate)")
    ap.add_argument("--window", type=float, help="receiver sampling window, s")
    ap.add_argument("--victim", action="append", default=[], help="only these victims")
    ap.add_argument("--aggressor", action="append", default=[], help="only these aggressors")
    ap.add_argument("--device", action="append", default=[],
                    help="NET=DEVICE: print boards.bus_noise() for that victim")
    ap.add_argument("--json", help="write the analysis")
    a = ap.parse_args(argv)
    result = json.load(open(a.result))
    if "runs" not in result:
        raise SystemExit("%s has no raw runs: use emsim.py's --out file" % a.result)
    try:
        res = analyse(result, a.swing, a.rise, a.margin,
                      receivers=_pairs(a.receiver), edges=_pairs(a.edges, float),
                      window=a.window, victims=set(a.victim) or None,
                      aggressors=set(a.aggressor) or None)
    except ValueError as e:
        raise SystemExit(str(e))
    for victim, row in sorted(res["victims"].items()):
        for agg, pair in sorted(row["aggressors"].items()):
            r = pair.get(row["receiver"], {})
            line = "%-14s <- %-14s %s end: peak %.3g V, margin x%.2f, %s" % (
                victim, agg, row["receiver"], r.get("peak_v", float("nan")),
                r.get("margin_ratio", float("nan")),
                "EXCEEDS for %.3g s" % r["t_over_s"] if r.get("exceeds") else "within margin")
            if "ber" in pair:
                line += ", ber %.3g" % pair["ber"]
            print(line)
        if "ber" in row:
            print("%-14s total ber %.3g" % (victim, row["ber"]))
    for call in bus_noise_args(res, _pairs(a.device)):
        print(call)
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
