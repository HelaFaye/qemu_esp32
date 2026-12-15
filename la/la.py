#!/usr/bin/env python3
"""The emulated GPIO's logic analyzer, on the host side.

  la.py sr CAPTURE.vcd OUT.sr [--rate 12e6] [--map GPIO5=D1,...] [--board B.json|none]
      a sigrok session PulseView opens (File > Open), sampled like a real analyzer
  la.py compare REAL.sr EMULATED.vcd --map D0=GPIO1,D1=GPIO2,... --sync D0
      [--tol 100e-9] [--ppm 50] [--segments N] [--tail S] [--rate 12e6] [--board B.json|none]
      Sync pulses are the sync channel's 4-50 us high pulses (a start-up glitch isn't
      one); pulses less than 0.1 s apart make a pass, and the last whole pass of each
      capture is used (N pulses: the emulated capture's; the last, as the first after a
      reset also does its drivers' one-time set-up). Then channel by channel and
      segment by segment (from each segment's sync pulse): the same number of edges,
      each within tol + ppm of its time. Exit 1 on a difference.
  la.py fit REAL.sr EMULATED.vcd --map ... --sync D0 [--icount N] [--cpu-segments 1,2]
      what to correct: per channel and per segment, emulated time = slope x real time +
      offset (least squares over paired edges). A slope off 1 is a rate the emulation
      gets wrong (a clock, or -icount's ns per instruction for the CPU-timed segments:
      the shift that fits them is printed); an offset is a fixed latency to model.
  la.py edges CAPTURE [--all]
      each channel's edge count, first and last edge, shortest pulse

The emulated side is sampled at --rate (12e6 default) as the real analyzer samples. If it
was recorded with the GPIO model's la-drive (each pin's drive and pull wires), its edges are
first moved to where the pin's voltage crosses the analyzer's threshold (pinsim.py: the
driver or pull resistors charging the pin's capacitance; --board gives the board's values,
--board none keeps the ideal edges).

A capture is a sigrok session (.sr: PulseView's File > Save) or a VCD (the emulator's
la-file; PulseView imports these too).
"""
import argparse
import bisect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from capture import Capture, read, write_sr  # noqa: E402
from pinsim import Board, has_drive, simulate  # noqa: E402

RATE = 12e6     # S/s: a cheap FX2 analyzer on 10 channels (what gpio-validate assumes)
BOARD_HELP = ("board.json[,more.json]: the board and analyzer for the emulated pins' analog edges "
              "(pinsim.py); default: pinsim's defaults if the capture has la-drive's wires; "
              "none: the emulator's ideal edges")


def parse_map(s):
    out = {}
    for pair in filter(None, (s or "").split(",")):
        a, b = pair.split("=")
        out[a.strip()] = b.strip()
    return out


def as_seen(cap, a):
    """The emulated capture as a real analyzer's input would see it. With the GPIO model's
    drive wires (la-drive) or --board, each pin's edges are moved to where its driver or
    pulls and its capacitance cross the analyzer's threshold (pinsim.py); --board none:
    the emulator's ideal edges. The drive and pull wires are dropped either way."""
    board = getattr(a, "board", None)
    if board != "none" and (board or has_drive(cap)):
        return simulate(cap, Board.load(board))
    names = [n for n in cap.names if "." not in n]
    return Capture(names, {n: cap.changes[n] for n in names}, cap.duration)


def windowed(a):
    cap = read(a.capture)
    if getattr(a, "board", "skip") != "skip":
        cap = as_seen(cap, a)               # before the window: each pin's past counts
    if getattr(a, "window", None):
        t0, t1 = (float(v) for v in a.window.split(":"))
        cap = cap.window(t0, t1)
    return cap


def cmd_sr(a):
    cap = windowed(a)
    m = parse_map(a.map)
    names = list(m) if m else cap.names
    write_sr(cap, a.out, rate=a.rate, names=names, rename=m)
    print("%s: %d channels, %.6f s at %g MS/s" % (a.out, len(names), cap.duration, a.rate / 1e6))


def cmd_edges(a):
    cap = windowed(a)
    for n in cap.names:
        if "." in n and not a.all:
            continue                        # la-drive's drive and pull wires (--all: them too)
        e = cap.edges(n)
        widths = [b - x for x, b in zip(e, e[1:])]
        print("%-10s %6d edges  first %s  last %s  shortest %s" % (
            n, len(e), "%.9f" % e[0] if e else "-", "%.9f" % e[-1] if e else "-",
            "%.1f ns" % (min(widths) * 1e9) if widths else "-"))


SYNC_MIN, SYNC_MAX = 4e-6, 50e-6       # s: a sync pulse's high time
PASS_GAP = 0.1                          # s: sync pulses further apart start another pass


def sync_pulses(cap, name, wmin=SYNC_MIN, wmax=SYNC_MAX):
    """Rising edges of the sync channel's pulses whose high time is within [wmin, wmax]
    (a start-up glitch or a channel held high isn't a sync pulse)."""
    ch = cap.changes[name]
    out = []
    for (t, lv), (t1, _) in zip(ch[1:], ch[2:] + [(float("inf"), 0)]):
        if lv == 1 and wmin <= t1 - t <= wmax:
            out.append(t)
    return out


def pass_groups(rises, gap=PASS_GAP):
    groups = []
    for t in rises:
        if groups and t - groups[-1][-1] < gap:
            groups[-1].append(t)
        else:
            groups.append([t])
    return groups


def choose_pass(groups, n):
    """The last pass with n sync pulses (a whole one), else None. The last, not the first:
    the first pass after a reset also does its drivers' one-time set-up."""
    for g in reversed(groups):
        if len(g) == n:
            return g
    return None


def segments(cap, chan, syncs, seg_len):
    """A channel's edges per segment, each from that segment's sync pulse: segment k runs
    from sync k to sync k + 1 (the last one for seg_len)."""
    edges = cap.edges(chan)
    out = []
    for k, t0 in enumerate(syncs):
        t1 = syncs[k + 1] if k + 1 < len(syncs) else t0 + seg_len
        out.append([t - t0 for t in edges if t0 <= t < t1])
    return out


def align(a, real, emu):
    """Both captures' sync pulses for one whole pass each, or an error string."""
    m = parse_map(a.map)
    wmin, wmax = (float(v) for v in a.sync_width.split(":"))
    se_all = pass_groups(sync_pulses(emu, m.get(a.sync, a.sync), wmin, wmax))
    if not se_all:
        return None, None, "no sync pulses in the emulated capture"
    n = a.segments or max(len(g) for g in se_all)
    se = choose_pass(se_all, n)
    sr_all = pass_groups(sync_pulses(real, a.sync, wmin, wmax))
    sr = choose_pass(sr_all, n)
    print("sync %s: passes of %s pulses (real), %s (emulated); using the last whole pass (%d)"
          % (a.sync, [len(g) for g in sr_all], [len(g) for g in se_all], n))
    if sr is None or se is None:
        return None, None, "no whole pass of %d sync pulses in %s" % (
            n, "the real capture" if sr is None else "the emulated capture")
    return sr, se, None


def last_len(sr, se, a):
    """How long the last segment runs: as long as the longest of the others, or --tail"""
    gaps = [b - x for x, b in zip(sr, sr[1:])] + [b - x for x, b in zip(se, se[1:])]
    return a.tail or (max(gaps) if gaps else 0.03)


def cmd_compare(a):
    real, emu = read(a.real), as_seen(read(a.emulated), a)
    exact = emu
    if a.rate:
        emu = emu.resample(a.rate)          # as the real analyzer would have recorded it
    sr, se, err = align(a, real, emu)
    if err:
        print("  FAIL: " + err)
        print("DIFFERENT")
        return 1
    m = parse_map(a.map)
    tail = last_len(sr, se, a)
    ok = True
    for rn, en in m.items():
        if rn == a.sync:
            continue
        rs, es = segments(real, rn, sr, tail), segments(emu, en, se, tail)
        xs = segments(exact, en, se, tail)
        cells = []
        row_ok = True
        for k, (xr, xe) in enumerate(zip(rs, es)):
            if not xr and not xe and not xs[k]:
                cells.append("-")
                continue
            widths = [b - x for x, b in zip(xs[k], xs[k][1:])]
            if a.rate and widths and min(widths) < 2 / a.rate:
                # Pulses under two samples: what the analyzer shows of them is its
                # sampling phase, not the signal; nothing to compare at this rate
                cells.append("unresolved (%d edges, pulses from %.0f ns)" % (len(xs[k]), min(widths) * 1e9))
                continue
            if len(xr) != len(xe):
                row_ok = False
                cells.append("%d/%d edges" % (len(xr), len(xe)))
                continue
            worst = 0.0
            bad = False
            for tr, te in zip(xr, xe):
                d = te - tr
                worst = max(worst, abs(d))
                bad |= abs(d) > a.tol + a.ppm * 1e-6 * max(tr, te)
            row_ok &= not bad
            cells.append(("%.0f ns" if worst < 1e-5 else "%.2f us") % (
                worst * 1e9 if worst < 1e-5 else worst * 1e6) + (" !" if bad else ""))
        ok &= row_ok
        print("  %-4s %s/%s: %s" % ("ok" if row_ok else "FAIL", rn, en,
                                    " | ".join("%d: %s" % (k, c) for k, c in enumerate(cells))))
    print("Per segment (from its sync pulse): the worst edge's difference, '!' beyond "
          "tol + ppm, or real/emulated edge counts where they differ; 'unresolved' where the "
          "emulated pulses are under two samples of --rate (only a faster analyzer can check them).")
    print("match" if ok else "DIFFERENT")
    return 0 if ok else 1


def cmd_fit(a):
    import math
    real, emu = read(a.real), as_seen(read(a.emulated), a)
    if a.rate:
        emu = emu.resample(a.rate)          # as the real analyzer would have recorded it
    sr, se, err = align(a, real, emu)
    if err:
        print("  " + err)
        return 1
    m = parse_map(a.map)
    tail = last_len(sr, se, a)
    cpu = {int(k) for k in (a.cpu_segments or "").split(",") if k != ""}
    cpu_slopes = []
    for rn, en in m.items():
        if rn == a.sync:
            continue
        for k, (xr, xe) in enumerate(zip(segments(real, rn, sr, tail),
                                         segments(emu, en, se, tail))):
            n = min(len(xr), len(xe))
            if n < 2:
                continue
            xr, xe = xr[:n], xe[:n]
            mx, my = sum(xr) / n, sum(xe) / n
            sxx = sum((x - mx) ** 2 for x in xr)
            slope = sum((x - mx) * (y - my) for x, y in zip(xr, xe)) / sxx if sxx else 1.0
            off = my - slope * mx
            # The slope's uncertainty from the sampling alone: each edge is known to one
            # sample (uniform error, rms q / sqrt(12)); over a short span that is large
            q = 1.0 / (a.rate or RATE)
            err = (q / math.sqrt(12)) * math.sqrt(2) / math.sqrt(sxx) if sxx else float("inf")
            if k in cpu:
                cpu_slopes.append(slope)
            ppm = (slope - 1) * 1e6
            print("  %s/%s segment %d: %d edges%s, emulated = %.6f x real %+.1f ns  "
                  "(%+.0f +- %.0f ppm%s)%s" % (
                      rn, en, k, n, "" if len(xr) == len(xe) else " (counts differ: paired in order)",
                      slope, off * 1e9, ppm, err * 1e6,
                      ", significant" if abs(ppm) > 3 * err * 1e6 else "",
                      "  [CPU-timed]" if k in cpu else ""))
    if cpu_slopes and a.icount is not None:
        mean = sum(cpu_slopes) / len(cpu_slopes)
        # -icount shift=N: 2^N ns per instruction; emulated time scales with it
        ns = 2 ** a.icount / mean
        print("CPU-timed segments %s: %.3f ns per instruction fits; -icount shift=%d gives %d"
              % (sorted(cpu), ns, round(math.log2(ns)), 2 ** round(math.log2(ns))))
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sr")
    s.add_argument("capture")
    s.add_argument("out")
    s.add_argument("--rate", type=float, default=RATE)
    s.add_argument("--board", help=BOARD_HELP)
    s.add_argument("--map", help="NAME=LABEL,...: the channels to keep, renamed")
    s.add_argument("--window", help="START:END in seconds: only that part, its times from START")
    s.set_defaults(fn=cmd_sr)
    e = sub.add_parser("edges")
    e.add_argument("capture")
    e.add_argument("--window", help="START:END in seconds")
    e.add_argument("--all", action="store_true", help="la-drive's GPIOn.oe and .pull wires too")
    e.set_defaults(fn=cmd_edges)
    c = sub.add_parser("compare")
    c.add_argument("real")
    c.add_argument("emulated")
    c.add_argument("--map", required=True, help="REAL=EMULATED,...")
    c.add_argument("--sync-width", default="%g:%g" % (SYNC_MIN, SYNC_MAX),
                   help="MIN:MAX seconds a sync pulse is high (default 4e-6:5e-5)")
    c.add_argument("--segments", type=int, help="sync pulses a pass (default: the emulated capture's)")
    c.add_argument("--tail", type=float, help="seconds the last segment runs (default: the longest other)")
    c.add_argument("--sync", required=True, help="the real capture's sync channel")
    c.add_argument("--tol", type=float, default=100e-9, help="seconds (default 100 ns)")
    c.add_argument("--ppm", type=float, default=50.0, help="clock error allowed (default 50)")
    c.add_argument("--rate", type=float, default=RATE,
                   help="the real analyzer's sample rate: the emulated capture is sampled "
                        "at it first (0: not); default 12e6")
    c.add_argument("--board", help=BOARD_HELP)
    c.set_defaults(fn=cmd_compare)
    f = sub.add_parser("fit")
    f.add_argument("real")
    f.add_argument("emulated")
    f.add_argument("--map", required=True)
    f.add_argument("--sync-width", default="%g:%g" % (SYNC_MIN, SYNC_MAX),
                   help="MIN:MAX seconds a sync pulse is high (default 4e-6:5e-5)")
    f.add_argument("--segments", type=int, help="sync pulses a pass (default: the emulated capture's)")
    f.add_argument("--tail", type=float, help="seconds the last segment runs (default: the longest other)")
    f.add_argument("--sync", required=True)
    f.add_argument("--icount", type=int, help="the shift the emulated capture ran with")
    f.add_argument("--board", help=BOARD_HELP)
    f.add_argument("--rate", type=float, default=RATE,
                   help="the real analyzer's sample rate (default 12e6): the emulated capture "
                        "is sampled at it, and it sets the slopes' uncertainty")
    f.add_argument("--cpu-segments", default="1,2",
                   help="segments timed by the CPU, for the -icount fit (default 1,2: "
                        "gpio-validate's burst and interrupt)")
    f.set_defaults(fn=cmd_fit)
    a = p.parse_args()
    sys.exit(a.fn(a) or 0)


if __name__ == "__main__":
    main()
