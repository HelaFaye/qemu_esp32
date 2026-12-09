#!/usr/bin/env python3
"""A KiCad board's traces through circuitRF's impedance analysis and layout review, by net.

    kicad/rfcheck.py BOARD.kicad_pcb [--circuitrf PATH] [--target 50] [--tol 10]
                     [--max-freq 2.5GHz] [--json OUT.json]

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


def by_net(impedance, segs):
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
           "nets": by_net(impedance, segs), "review": None}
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


def report(s):
    lines = ["%s: traces against %g ohm, by net" % (s["board"], s["target_ohms"])]
    for net in sorted(s["nets"], key=lambda n: (n is None, str(n))):
        for t in s["nets"][net]:
            lines.append("  %-14s %-5s %-5s Z0 %.1f-%.1f ohm (avg %.1f), %s, %d um long, %g um wide"
                         % (net or "(no net)", t["layer"], t["verdict"].upper(), t["z0"][0],
                            t["z0"][2], t["z0"][1], t["type"], t["length_um"], t["width_um"][0]))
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


if __name__ == "__main__":
    main()
