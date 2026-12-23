#!/usr/bin/env python3
"""Plan how to split an emsim.py solve across devices, from measured speeds.

emsim.py solves one net per openEMS run, and the runs are independent, so the nets of a
model can be spread over devices: CPU engines, GPU engines, other machines. Whether that
beats the fastest device alone depends on the hardware: devices with their own memory add
up, while a CPU and an integrated GPU share one memory bus and slow each other down. This
tool decides from measurements, not assumptions.

1. Measure. Every emsim.py run records its engine, cells, steps, solver seconds and
   MCells/s. EMSIM_DEVICE names the device (default: the engine) and EMSIM_ALONGSIDE lists
   the devices solving at the same time (empty when alone):

       EMSIM_DEVICE=laptop-avx2 OPENEMS_ENGINE=cpu kicad/emsim.py ... --out a.json
       EMSIM_DEVICE=laptop-avx2 EMSIM_ALONGSIDE=laptop-gpu OPENEMS_ENGINE=cpu ... &
       EMSIM_DEVICE=laptop-gpu EMSIM_ALONGSIDE=laptop-avx2 OPENEMS_ENGINE=gpu ... &

2. Profile: the median speed of each device alone and alongside each set of others.

       kicad/emsplan.py profile a.json b.json c.json --out profile.json

3. Plan: given each net's work (cells x steps, from an earlier result of the same model or
   an estimate), simulate every assignment of nets to devices (or a greedy one when there
   are too many), each device's speed changing as the others start and finish. A split is
   recommended only if it beats the fastest single device by more than --noise.

       kicad/emsplan.py plan --profile profile.json --work a.json
       kicad/emsplan.py plan --profile profile.json --nets CLK,CS,DI --cells 1.6e6 --steps 85000

The predictions are only as good as the profile: a pairing that was never measured is
refused unless --assume-independent says devices do not slow each other down.
"""
import argparse
import itertools
import json
import statistics
import sys


class PlanError(ValueError):
    pass


def timings(results):
    """(net, timing) for every run of the given emsim results that carries a timing."""
    out = []
    for r in results:
        for net, run in r.get("runs", {}).items():
            t = run.get("timing")
            if t and t.get("mcells_per_s"):
                out.append((net, t))
    return out


def build_profile(results):
    """{"devices": {device: {"alone": MCells/s, "with": {"a,b": MCells/s}, "overhead_s": s,
    "runs": n}}}: medians over the runs."""
    speeds, overheads = {}, {}
    for _net, t in timings(results):
        key = ",".join(t.get("alongside", []))
        speeds.setdefault(t["device"], {}).setdefault(key, []).append(t["mcells_per_s"])
        if "wall_s" in t and "solve_s" in t:
            overheads.setdefault(t["device"], []).append(max(0.0, t["wall_s"] - t["solve_s"]))
    devices = {}
    for dev, by_key in speeds.items():
        d = {"with": {}, "runs": sum(len(v) for v in by_key.values()),
             "overhead_s": statistics.median(overheads.get(dev, [0.0]))}
        for key, vals in by_key.items():
            if key:
                d["with"][key] = statistics.median(vals)
            else:
                d["alone"] = statistics.median(vals)
        devices[dev] = d
    return {"devices": devices}


def rate(profile, dev, busy_others, assume_independent=False):
    """MCells/s of dev while the devices in busy_others also solve."""
    d = profile["devices"][dev]
    if not busy_others:
        if "alone" not in d:
            raise PlanError("no measurement of %s alone" % dev)
        return d["alone"]
    key = ",".join(sorted(busy_others))
    if key in d.get("with", {}):
        return d["with"][key]
    if assume_independent and "alone" in d:
        return d["alone"]
    raise PlanError("no measurement of %s alongside %s (measure it, or pass --assume-independent)"
                    % (dev, key))


def simulate(assignment, work, profile, assume_independent=False):
    """Wall time of solving work[net] (cell-steps) with nets on devices as assigned
    ({device: [net, ...]}, solved in that order). Each run costs the device's overhead
    first; every device's speed follows the set of devices busy at that moment."""
    queues = {d: list(nets) for d, nets in assignment.items() if nets}
    # state per device: remaining overhead seconds, remaining cell-steps of the current net
    cur = {}
    for d, q in queues.items():
        cur[d] = [profile["devices"][d].get("overhead_s", 0.0), work[q.pop(0)]]
    t = 0.0
    while cur:
        busy = set(cur)
        # time until the next event: a device ends its overhead or its net
        step, speeds = None, {}
        for d, (ov, left) in cur.items():
            speeds[d] = rate(profile, d, busy - {d}, assume_independent) * 1e6
            dt = ov if ov > 0 else left / speeds[d]
            step = dt if step is None else min(step, dt)
        t += step
        for d in list(cur):
            ov, left = cur[d]
            if ov > 0:
                ov = max(0.0, ov - step)
                if ov <= 1e-9:
                    ov = 0.0
            else:
                left -= speeds[d] * step
            if ov == 0 and left <= 1e-6 * max(1.0, work_max(work)):
                if queues[d]:
                    cur[d] = [profile["devices"][d].get("overhead_s", 0.0), work[queues[d].pop(0)]]
                else:
                    del cur[d]
            else:
                cur[d] = [ov, left]
    return t


def work_max(work):
    return max(work.values()) if work else 1.0


def plan(work, profile, devices=None, noise=0.10, assume_independent=False, exhaustive_limit=20000):
    """The fastest assignment found, the fastest single device, and the recommendation."""
    devices = sorted(devices or profile["devices"])
    for d in devices:
        if d not in profile["devices"]:
            raise PlanError("device %s is not in the profile" % d)
    nets = sorted(work, key=lambda n: -work[n])           # largest first
    singles = {}
    for d in devices:
        try:
            singles[d] = simulate({d: nets}, work, profile, assume_independent)
        except PlanError:
            pass
    if not singles:
        raise PlanError("no device has a measurement alone")
    best_single = min(singles, key=singles.get)
    candidates = []
    if len(devices) ** len(nets) <= exhaustive_limit:
        for combo in itertools.product(devices, repeat=len(nets)):
            a = {d: [n for n, c in zip(nets, combo) if c == d] for d in devices}
            candidates.append(a)
    else:                                                  # greedy: each net to the device that finishes it first
        a = {d: [] for d in devices}
        for n in nets:
            best = None
            for d in devices:
                trial = {k: v + ([n] if k == d else []) for k, v in a.items()}
                try:
                    tt = simulate(trial, {m: work[m] for m in sum(trial.values(), [])}, profile, assume_independent)
                except PlanError:
                    continue
                if best is None or tt < best[0]:
                    best = (tt, d)
            a[best[1]].append(n)
        candidates.append(a)
    best = None
    for a in candidates:
        try:
            tt = simulate(a, work, profile, assume_independent)
        except PlanError:
            continue
        if best is None or tt < best[0]:
            best = (tt, a)
    split_t, split_a = best
    gain = 1.0 - split_t / singles[best_single]
    use_split = sum(1 for v in split_a.values() if v) > 1 and gain > noise
    chosen = {d: v for d, v in split_a.items() if v} if use_split else {best_single: nets}
    return {"recommendation": "split" if use_split else "single device",
            "assignment": chosen,
            "predicted_s": split_t if use_split else singles[best_single],
            "best_split": {"assignment": {d: v for d, v in split_a.items() if v}, "predicted_s": split_t},
            "single_device_s": singles, "best_single": best_single,
            "gain_of_split": gain, "noise": noise}


def work_from_results(results, nets=None):
    w = {}
    for net, t in timings(results):
        if nets is None or net in nets:
            w[net] = t["cells"] * t["steps"]
    return w


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("profile", help="device speeds from emsim results")
    p.add_argument("results", nargs="+")
    p.add_argument("--out")
    q = sub.add_parser("plan", help="split nets across devices")
    q.add_argument("--profile", required=True)
    q.add_argument("--work", nargs="+", help="emsim results of the same model: each net's cells x steps")
    q.add_argument("--nets", help="comma-separated nets, with --cells and --steps when no --work")
    q.add_argument("--cells", type=float)
    q.add_argument("--steps", type=float)
    q.add_argument("--devices", help="comma-separated subset of the profile's devices")
    q.add_argument("--noise", type=float, default=0.10, help="run-to-run spread to beat (default 0.10)")
    q.add_argument("--assume-independent", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "profile":
        prof = build_profile([json.load(open(r)) for r in a.results])
        text = json.dumps(prof, indent=1)
        if a.out:
            open(a.out, "w").write(text + "\n")
        print(text)
        return 0
    prof = json.load(open(a.profile))
    if a.work:
        work = work_from_results([json.load(open(r)) for r in a.work],
                                 set(a.nets.split(",")) if a.nets else None)
    elif a.nets and a.cells and a.steps:
        work = {n: a.cells * a.steps for n in a.nets.split(",")}
    else:
        ap.error("give --work, or --nets with --cells and --steps")
    if not work:
        ap.error("no work: the results carry no timing for those nets")
    try:
        res = plan(work, prof, a.devices.split(",") if a.devices else None, a.noise, a.assume_independent)
    except PlanError as e:
        raise SystemExit("emsplan: %s" % e)
    print("recommendation: %s, predicted %.0f s" % (res["recommendation"], res["predicted_s"]))
    for d, s in sorted(res["single_device_s"].items(), key=lambda kv: kv[1]):
        print("  %-20s alone: %.0f s" % (d, s))
    print("  best split: %.0f s (%+.1f%% vs %s), %s" % (res["best_split"]["predicted_s"], -100 * res["gain_of_split"],
                                                       res["best_single"], res["best_split"]["assignment"]))
    for d, nets in res["assignment"].items():
        print("  %s: --excite %s" % (d, ",".join(nets)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
