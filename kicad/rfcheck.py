#!/usr/bin/env python3
"""A KiCad board's traces through circuitRF's impedance analysis and layout review, by net.

    kicad/rfcheck.py BOARD.kicad_pcb [--circuitrf PATH] [--target 50] [--tol 10]
                     [--max-freq 2.5GHz] [--json OUT.json]
                     [--pins GPIO9=SDA,GPIO10=SCL --board-json BOARD.json]

circuitRF (https://github.com/potatobeanradio/circuitRF, MIT; its command line is its
installed executable, `circuitrf`, or $CIRCUITRF) converts the board (`convert --to clay`),
cuts every trace into quasi-static cross-sections over the board's stackup (`impedance
--no-scope`: Z0 per trace, its line type, a return path that breaks) and runs its layout
review (`review`: coupled lines, stacked traces, edge copper, ground vias). Its reports
give traces by position; this maps each back to its KiCad net by the track segments, so
what kiboard calls a bus (SPI's clock, I2C's SDA) gets its traces' numbers.

circuitRF needs the board's stackup (KiCad: Board Setup > Physical Stackup, saved into the
.kicad_pcb) and refuses without one; so does this, saying so. Checks circuitRF can't run
(no ground plane flagged, no board outline function) are listed as not run, with its
reason. circuitRF is optional: nothing else in kicad/ needs it.

Each trace's capacitance follows from its Z0 and length: C = length sqrt(eps_eff) / (c Z0),
eps_eff from the stackup's dielectric next to its layer (Hammerstad's microstrip formula;
eps_r itself for other line types, an upper bound). `--pins` names the nets on the chip's
pins and `--board-json` writes their sums as la/pinsim.py's per-pin `c_trace`, added to its
`c_pin` (the pad, the wire and the analyzer's input).
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from kiboard import child, children, parse_sexpr, value  # noqa: E402

MATCH_MM = 0.05         # a trace's end and a segment's end within this are the same point
C0 = 299792458.0        # m/s


def stackup(path):
    """The board's stackup, top to bottom: [(name, type, thickness mm, epsilon_r)]"""
    tree = parse_sexpr(open(path, encoding="utf-8").read())
    st = child(child(tree, "setup") or [], "stackup") or []
    out = []
    for lay in children(st, "layer"):
        er = value(lay, "epsilon_r")
        th = value(lay, "thickness")
        out.append((str(lay[1]), value(lay, "type"), float(th) if th is not None else None,
                    float(er) if er is not None else None))
    return out


def eps_eff(stack, layer, width_um, kind):
    """The trace's effective permittivity: Hammerstad's microstrip formula over the
    dielectric next to its layer; eps_r for other line types (an upper bound); None
    without a dielectric with epsilon_r beside it"""
    names = [n for n, _, _, _ in stack]
    if layer not in names:
        return None
    i = names.index(layer)
    # Only the board's dielectrics (KiCad: "dielectric N", core or prepreg): a solder mask
    # can carry an epsilon_r too, but it is 10-20 um over the trace, not what it's over
    near = [stack[j] for j in (i - 1, i + 1) if 0 <= j < len(stack)
            and stack[j][1] in ("core", "prepreg") and stack[j][3] is not None and stack[j][2]]
    if not near:
        return None
    if kind != "microstrip":
        return max(d[3] for d in near)
    _, _, h, er = near[0]
    u = width_um / 1000.0 / h
    return (er + 1) / 2 + (er - 1) / 2 / math.sqrt(1 + 12 / u)


def trace_farads(t, stack, layer):
    """A trace's capacitance to its reference, F; None if its permittivity isn't known"""
    ee = eps_eff(stack, layer, t["widthMin"], t["configuration"])
    if ee is None or not t.get("z0Mean"):
        return None
    return t["length"] * 1e-6 * math.sqrt(ee) / (C0 * t["z0Mean"])


def find_circuitrf(given=None):
    for c in (given, os.environ.get("CIRCUITRF"), shutil.which("circuitrf"),
              shutil.which("circuitRF")):
        if c and os.path.exists(c):
            return c
    return None


def segments(path):
    """The board's track segments: (layer, (x0, y0), (x1, y1), net) in mm"""
    tree = parse_sexpr(open(path, encoding="utf-8").read())
    nets = {}
    for n in children(tree, "net"):
        if len(n) >= 3:
            nets[str(n[1])] = n[2]
    out = []
    for s in children(tree, "segment"):
        start, end = child(s, "start"), child(s, "end")
        net = value(s, "net")
        net = nets.get(str(net), net)
        out.append((value(s, "layer"), (float(start[1]), float(start[2])),
                    (float(end[1]), float(end[2])), net))
    return out


def has_stackup(path):
    tree = parse_sexpr(open(path, encoding="utf-8").read())
    setup = child(tree, "setup")
    return setup is not None and child(setup, "stackup") is not None


def to_mm(p_um):
    """circuitRF's points (um, y up) as KiCad's (mm, y down)"""
    return (p_um[0] / 1000.0, -p_um[1] / 1000.0)


def net_at(segs, layer, p_um):
    """The net of the segment with an end at circuitRF's point p on that layer"""
    p = to_mm(p_um)
    best, best_d = None, MATCH_MM
    for lay, a, b, net in segs:
        if lay != layer:
            continue
        for q in (a, b):
            d = math.dist(p, q)
            if d <= best_d:
                best, best_d = net, d
    return best


def by_net(impedance, segs, stack=()):
    """{net: [trace, ...]} with each trace's numbers; traces no segment end matches go
    under None"""
    out = {}
    for layer in impedance.get("layers", []):
        for t in layer.get("traces", []):
            net = net_at(segs, layer["layer"], t["start"]) or net_at(segs, layer["layer"], t["end"])
            out.setdefault(net, []).append({
                "layer": layer["layer"], "id": t["id"], "verdict": t["verdict"],
                "length_um": t["length"], "width_um": [t["widthMin"], t["widthMax"]],
                "z0": [t["z0Min"], t["z0Mean"], t["z0Max"]], "type": t["configuration"],
                "issues": [i["message"] for i in t.get("issues", [])],
                "notes": t.get("notes", []),
                "c_pf": (lambda f: None if f is None else f * 1e12)(
                    trace_farads(t, stack, layer["layer"])),
            })
    return out


def run(cli, args, cwd):
    r = subprocess.run([cli] + args, cwd=cwd, capture_output=True, text=True, timeout=900)
    try:
        doc = json.loads(r.stdout) if "--json" in args else None
    except json.JSONDecodeError:
        doc = None
    return r, doc


def check(board, cli, target=50.0, tol=10.0, max_freq=None):
    """circuitRF's analysis of the board, by net, or raises RuntimeError saying why not"""
    if not has_stackup(board):
        raise RuntimeError("%s has no stackup: circuitRF needs one (KiCad: Board Setup > "
                           "Physical Stackup, then save)" % board)
    work = tempfile.mkdtemp(prefix="rfcheck-")
    try:
        r, _ = run(cli, ["convert", os.path.abspath(board), "-o", os.path.join(work, "cells"),
                         "--to", "clay"], work)
        cell = os.path.join(work, "cells", os.path.splitext(os.path.basename(board))[0])
        if r.returncode or not os.path.isdir(cell):
            raise RuntimeError("circuitRF couldn't convert %s:\n%s" % (board, r.stderr[-2000:]))
        imp_args = ["impedance", cell, "--no-scope", "--target", "%g" % target,
                    "--tol", "%g" % tol, "--warn", "%g" % (tol * 2), "--json"]
        if max_freq:
            imp_args[-1:-1] = ["--max-freq", max_freq]
        _, imp = run(cli, imp_args, work)
        _, rev = run(cli, ["review", cell, "--json"], work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    # Its exit code (and "status") says whether a trace failed; the result is there either way
    if imp is None or "impedance" not in (imp.get("result") or {}):
        why = "; ".join(d["message"] for d in (imp or {}).get("diagnostics", [])) or "no report"
        raise RuntimeError("circuitRF's impedance analysis failed: " + why)
    return summarize(board, imp["result"]["impedance"], (rev or {}).get("result", {}).get("review"))


def summarize(board, impedance, review):
    segs = segments(board)
    out = {"board": os.path.basename(board), "target_ohms": impedance["targetOhms"],
           "nets": by_net(impedance, segs, stackup(board)), "review": None}
    if review:
        out["review"] = {
            "ran": [c["id"] for c in review["checks"] if c["state"] == "ran"],
            # (its impedance check is the analysis above, run here with every trace in scope)
            "not_run": {c["id"]: c.get("reason", "") for c in review["checks"]
                        if c["state"] != "ran" and c["id"] != "impedance"},
            "findings": [f for f in review.get("findings", [])
                         if f.get("severity") != "note" and f.get("check") != "impedance"],
        }
    return out


def pin_board(s, pins):
    """la/pinsim.py's board.json for these pins ({GPIO: net}): each pin's traces'
    capacitance summed, as c_trace (F); nets without traces or a known capacitance are
    left out and listed"""
    out, missing = {}, []
    for pin, net in pins.items():
        cs = [t["c_pf"] for t in s["nets"].get(net, [])]
        if not cs or None in cs:
            missing.append("%s (%s)" % (pin, net))
            continue
        out[pin] = {"c_trace": sum(cs) * 1e-12}
    return {"pins": out}, missing


def report(s):
    lines = ["%s: traces against %g ohm, by net" % (s["board"], s["target_ohms"])]
    for net in sorted(s["nets"], key=lambda n: (n is None, str(n))):
        for t in s["nets"][net]:
            lines.append("  %-14s %-5s %-5s Z0 %.1f-%.1f ohm (avg %.1f), %s, %d um long, %g um wide%s"
                         % (net or "(no net)", t["layer"], t["verdict"].upper(), t["z0"][0],
                            t["z0"][2], t["z0"][1], t["type"], t["length_um"], t["width_um"][0],
                            ", %.2f pF" % t["c_pf"] if t.get("c_pf") is not None else ""))
            lines += ["      ! " + i for i in t["issues"]]
    rv = s["review"]
    if rv:
        lines.append("layout review: ran %s" % (", ".join(rv["ran"]) or "nothing"))
        lines += ["  %s: %s" % (f["check"], f.get("sentence", "")) for f in rv["findings"]]
        lines += ["  not run, %s: %s" % (k, v) for k, v in rv["not_run"].items()]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board")
    ap.add_argument("--circuitrf", help="circuitRF's executable (default: $CIRCUITRF, then circuitrf on PATH)")
    ap.add_argument("--target", type=float, default=50.0)
    ap.add_argument("--tol", type=float, default=10.0)
    ap.add_argument("--max-freq", help="the highest frequency the traces carry, with its unit (2.5GHz)")
    ap.add_argument("--json", help="write the summary here")
    ap.add_argument("--pins", help="GPIO9=NET,...: the nets on the chip's pins, for --board-json")
    ap.add_argument("--board-json", help="write la/pinsim.py's per-pin trace capacitance here")
    a = ap.parse_args()
    cli = find_circuitrf(a.circuitrf)
    if not cli:
        sys.exit("rfcheck: circuitRF isn't installed (https://github.com/potatobeanradio/circuitRF/"
                 "releases; or --circuitrf PATH, or $CIRCUITRF)")
    try:
        s = check(a.board, cli, a.target, a.tol, a.max_freq)
    except RuntimeError as e:
        sys.exit("rfcheck: %s" % e)
    print(report(s))
    if a.json:
        json.dump(s, open(a.json, "w"), indent=1)
    if a.board_json:
        pins = dict(p.split("=", 1) for p in filter(None, (a.pins or "").split(",")))
        board, missing = pin_board(s, pins)
        json.dump(board, open(a.board_json, "w"), indent=1)
        if missing:
            print("no trace capacitance for " + ", ".join(missing))


if __name__ == "__main__":
    main()
