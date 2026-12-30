#!/usr/bin/env python3
"""A board's nets in openEMS: S-parameters, delay and crosstalk from the routing itself.

kiboard.py says how the board is wired and rfcheck.py gives each trace a quasi-static Z0
and capacitance. This goes one step further for a few chosen nets: it builds the board's
copper (tracks, pads, vias and KiCad's own filled zones) over its stackup as an openEMS
FDTD model, puts a lumped port on each end of each net (from the pad to the nearest
ground copper on its layer), excites each net's first port in turn and reduces the
result to what the emulator's pin model can use: per net its insertion loss and group
delay, and per pair of nets the near- and far-end coupling.

    kicad/emsim.py board.kicad_pcb --net SP2_CLK=J1.4,J2.4 --net SP2_CS=J1.7,J2.7 \\
        --ground SP2_GND_CONTACT_2 --out exi-si.json [--fmax 5e9 --res 0.1]
    kicad/emsim.py board.kicad_pcb --geometry geometry.json ...   (no openEMS: the model only)

The geometry and the reduction are plain Python and are tested without openEMS
(test_emsim.py). The solve needs openEMS's Python modules (CSXCAD, openEMS; build them
with openEMS-Project's update_openEMS.sh --python) and takes minutes per net. Its results
are derived values for that geometry, stackup and port choice, not measurements: the
ports are 50 ohm lumped ports, so what lies beyond the board (a connector, a cable, the
far chip's input) is not in them.
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kiboard import child, children, parse_sexpr, value  # noqa: E402

COPPER_LAYERS = ("F.Cu", "B.Cu")
ARC_STEPS = 16          # segments per circle when a round pad or via becomes a polygon


# ---------------------------------------------------------------------------------------
# Geometry from the .kicad_pcb


def _net_names(tree):
    """KiCad 7/8 list nets as (net N "name"); KiCad 9 boards may name them inline only"""
    return {str(n[1]): n[2] for n in children(tree, "net") if len(n) >= 3}


def _net_of(node, names):
    n = child(node, "net")
    if not n or len(n) < 2:
        return None
    if len(n) >= 3:
        return n[2]
    return names.get(str(n[1]), n[1])


def stackup(tree):
    """The copper layers' heights: {'F.Cu': z_mm, 'B.Cu': 0.0}, the dielectric between
    (thickness mm, epsilon_r, loss tangent) and the copper thickness; a two-layer board
    only (an inner layer raises ValueError)"""
    st = child(child(tree, "setup") or [], "stackup")
    if st is None:
        raise ValueError("the board has no stackup (KiCad: Board Setup > Physical Stackup)")
    copper, diel = [], []
    for lay in children(st, "layer"):
        kind = value(lay, "type")
        if kind == "copper":
            copper.append((str(lay[1]), float(value(lay, "thickness", 0.035))))
        elif kind in ("core", "prepreg"):
            diel.append((float(value(lay, "thickness")), float(value(lay, "epsilon_r", 4.5)),
                         float(value(lay, "loss_tangent", 0.0))))
    if [c[0] for c in copper] != list(COPPER_LAYERS) or len(diel) != 1:
        raise ValueError("only two-layer boards (F.Cu, one dielectric, B.Cu) are modelled")
    h, er, tand = diel[0]
    return {"z": {"F.Cu": h, "B.Cu": 0.0}, "h": h, "epsilon_r": er, "loss_tangent": tand,
            "copper_t": copper[0][1]}


def _rot(px, py, deg):
    """KiCad's rotation (degrees counter-clockwise on screen, y down)"""
    a = math.radians(deg)
    return px * math.cos(a) + py * math.sin(a), -px * math.sin(a) + py * math.cos(a)


def _circle(cx, cy, r, n=ARC_STEPS):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n))
            for k in range(n)]


def _segment_poly(a, b, w):
    """A track segment as a polygon: its rectangle, extended by w/2 at each end (KiCad
    draws round ends; the square end over-covers by at most 0.21 w^2/4 per end)"""
    (x0, y0), (x1, y1) = a, b
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length == 0:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = dx / length, dy / length
    nx, ny, h = -uy, ux, w / 2
    x0, y0, x1, y1 = x0 - ux * h, y0 - uy * h, x1 + ux * h, y1 + uy * h
    return [(x0 + nx * h, y0 + ny * h), (x1 + nx * h, y1 + ny * h),
            (x1 - nx * h, y1 - ny * h), (x0 - nx * h, y0 - ny * h)]


def _pad_poly(shape, sx, sy, cx, cy, deg):
    if shape == "circle":
        return _circle(cx, cy, sx / 2)
    if shape == "oval":
        r = min(sx, sy) / 2
        if sx >= sy:
            ends = [(-(sx / 2 - r), 0), (sx / 2 - r, 0)]
        else:
            ends = [(0, -(sy / 2 - r)), (0, sy / 2 - r)]
        pts = []
        for i, (ex, ey) in enumerate(ends):
            start = 90 if (sx >= sy and i == 0) or (sx < sy and i == 1) else -90
            if sx < sy:
                start = 180 if i == 0 else 0
            for k in range(ARC_STEPS // 2 + 1):
                a = math.radians(start + 180 * k / (ARC_STEPS // 2))
                pts.append((ex + r * math.cos(a), ey - r * math.sin(a)))
        local = pts
    else:   # rect, roundrect, trapezoid, custom: the pad's bounding rectangle
        local = [(-sx / 2, -sy / 2), (sx / 2, -sy / 2), (sx / 2, sy / 2), (-sx / 2, sy / 2)]
    out = []
    for px, py in local:
        rx, ry = _rot(px, py, deg)
        out.append((cx + rx, cy + ry))
    return out


def board(path):
    """The board's copper as polygons, its vias and drilled pads, and its stackup:
    {"stackup", "copper": [{"layer", "net", "kind", "ref", "poly"}], "barrels":
    [{"net", "x", "y", "r"}], "outline": (x0, y0, x1, y1)}"""
    text = open(path, encoding="utf-8").read()
    tree = parse_sexpr(text)
    names = _net_names(tree)
    out = {"stackup": stackup(tree), "copper": [], "barrels": [],
           "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}

    for s in children(tree, "segment"):
        lay = value(s, "layer")
        if lay not in COPPER_LAYERS:
            continue
        a, b = child(s, "start"), child(s, "end")
        out["copper"].append({"layer": lay, "net": _net_of(s, names), "kind": "track",
                              "poly": _segment_poly((float(a[1]), float(a[2])),
                                                    (float(b[1]), float(b[2])),
                                                    float(value(s, "width")))})
    for v in children(tree, "via"):
        at = child(v, "at")
        x, y = float(at[1]), float(at[2])
        size, drill = float(value(v, "size")), float(value(v, "drill"))
        net = _net_of(v, names)
        for lay in COPPER_LAYERS:
            out["copper"].append({"layer": lay, "net": net, "kind": "via",
                                  "poly": _circle(x, y, size / 2)})
        out["barrels"].append({"net": net, "x": x, "y": y, "r": drill / 2})

    for fp in children(tree, "footprint"):
        at = child(fp, "at")
        fx, fy = float(at[1]), float(at[2])
        frot = float(at[3]) if len(at) > 3 else 0.0
        ref = None
        for p in children(fp, "property"):
            if len(p) > 2 and p[1] == "Reference":
                ref = p[2]
        if ref is None:
            ref = value(fp, "fp_text") or "?"
        for pad in children(fp, "pad"):
            kind = pad[2] if len(pad) > 2 else "smd"
            shape = pad[3] if len(pad) > 3 else "rect"
            pat = child(pad, "at")
            px, py = float(pat[1]), float(pat[2])
            prot = float(pat[3]) if len(pat) > 3 else frot
            sz = child(pad, "size")
            sx, sy = float(sz[1]), float(sz[2])
            rx, ry = _rot(px, py, frot)
            cx, cy = fx + rx, fy + ry
            layers = child(pad, "layers") or []
            lays = [lay for lay in COPPER_LAYERS
                    if lay in layers[1:] or "*.Cu" in layers[1:]]
            net = _net_of(pad, names)
            for lay in lays:
                out["copper"].append({"layer": lay, "net": net, "kind": "pad",
                                      "ref": "%s.%s" % (ref, pad[1]),
                                      "poly": _pad_poly(shape, sx, sy, cx, cy, prot)})
            drill = child(pad, "drill")
            if kind == "thru_hole" and drill and len(drill) > 1:
                d = float(drill[1]) if drill[1] != "oval" else float(drill[2])
                out["barrels"].append({"net": net, "x": cx, "y": cy, "r": d / 2})

    for z in children(tree, "zone"):
        net = value(z, "net_name") or _net_of(z, names)
        for fpoly in children(z, "filled_polygon"):
            lay = value(fpoly, "layer")
            pts = child(fpoly, "pts")
            if lay not in COPPER_LAYERS or not pts:
                continue
            poly = [(float(p[1]), float(p[2])) for p in children(pts, "xy")]
            if len(poly) >= 3:
                out["copper"].append({"layer": lay, "net": net, "kind": "zone", "poly": poly})

    edges = []
    for g in children(tree, "gr_line") + children(tree, "gr_arc"):
        if value(g, "layer") == "Edge.Cuts":
            for k in ("start", "mid", "end"):
                p = child(g, k)
                if p:
                    edges.append((float(p[1]), float(p[2])))
    if not edges:
        raise ValueError("the board has no Edge.Cuts outline")
    xs, ys = [p[0] for p in edges], [p[1] for p in edges]
    out["outline"] = (min(xs), min(ys), max(xs), max(ys))
    return out


# ---------------------------------------------------------------------------------------
# Ports: from a pad to the nearest ground copper on its layer


def _point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def _ray_hits(x, y, dx, dy, poly):
    """Distances along (dx, dy), a unit axis direction, at which the ray crosses the
    polygon's edges"""
    hits = []
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if dx:          # horizontal ray: edges spanning y
            if (y0 > y) != (y1 > y):
                xc = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
                t = (xc - x) * dx
                if t > 0:
                    hits.append(t)
        else:
            if (x0 > x) != (x1 > x):
                yc = y0 + (x - x0) * (y1 - y0) / (x1 - x0)
                t = (yc - y) * dy
                if t > 0:
                    hits.append(t)
    return hits


def add_reference(geo, net, x0, y0, x1, y1, layer=None):
    """Extra reference copper of `net`: what lies beyond the board and ties grounds together
    (e.g. a connector's ground contacts joined in the console). A rectangle on both copper
    layers and solid through the board's thickness, or, with `layer`, a sheet on that layer
    only (a tab joining one face's contacts to it). It is an assumption of the model and is
    listed in the result."""
    poly = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for lay in ([layer] if layer else COPPER_LAYERS):
        geo["copper"].append({"layer": lay, "net": net, "kind": "reference", "poly": poly})
    geo.setdefault("references", []).append({"net": net, "box": [x0, y0, x1, y1],
                                             "layer": layer})


def port(geo, pad_ref, ground, layer=None):
    """A lumped port from pad_ref (e.g. "J1.4") to the nearest reference copper (net in
    `ground`, a name or a list of names) on the pad's layer, along x or y, whichever is
    shortest without crossing any other net's copper: {"ref", "layer", "z", "start",
    "stop", "dir", "gap_mm", "ground_net"}. Its ends are the pad's edge and the reference
    copper's edge on the line through the pad's centre."""
    grounds_n = [ground] if isinstance(ground, str) else list(ground)
    pads = [c for c in geo["copper"] if c["kind"] == "pad" and c.get("ref") == pad_ref
            and (layer is None or c["layer"] == layer)]
    if not pads:
        raise ValueError("no pad %s%s" % (pad_ref, " on " + layer if layer else ""))
    best = None
    for pad in pads:
        xs = [p[0] for p in pad["poly"]]
        ys = [p[1] for p in pad["poly"]]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        same = [c for c in geo["copper"] if c["layer"] == pad["layer"]]
        refs = [c for c in same if c["net"] in grounds_n]
        # anything but the reference blocks the path, the net's own track included (a port
        # laid along its own trace would be shorted by it); the pad itself does not
        others = [c["poly"] for c in same if c["net"] not in grounds_n and c is not pad]
        for dx, dy, axis in ((1, 0, "x"), (-1, 0, "x"), (0, 1, "y"), (0, -1, "y")):
            edge = max(_ray_hits(cx, cy, dx, dy, pad["poly"]) or [0.0])
            entries = []
            for g in refs:
                for t in _ray_hits(cx, cy, dx, dy, g["poly"]):
                    if t > edge and _point_in_poly(cx + dx * (t + 1e-4), cy + dy * (t + 1e-4),
                                                   g["poly"]):
                        entries.append((t, g["net"]))
            if not entries:
                continue
            t_gnd, gnet = min(entries)
            # another net's copper between the pad's edge and the reference: not a port
            blocked = any(edge < t < t_gnd for o in others for t in _ray_hits(cx, cy, dx, dy, o))
            if blocked:
                continue
            gap = t_gnd - edge
            if gap < 1e-3:          # touching: no gap to put a port across
                continue
            if best is None or gap < best[0]:
                start = (cx + dx * edge, cy + dy * edge)
                stop = (cx + dx * t_gnd, cy + dy * t_gnd)
                best = (gap, pad["layer"], start, stop, axis, gnet)
    if best is None:
        raise ValueError("no clear path from %s to %s copper along x or y"
                         % (pad_ref, "/".join(grounds_n)))
    gap, lay, start, stop, axis, gnet = best
    return {"ref": pad_ref, "layer": lay, "z": geo["stackup"]["z"][lay], "start": start,
            "stop": stop, "dir": axis, "gap_mm": round(gap, 4), "ground_net": gnet}


# ---------------------------------------------------------------------------------------
# The openEMS model and solve


def _openems():
    try:
        from CSXCAD import ContinuousStructure  # noqa: F401
        import openEMS  # noqa: F401
    except ImportError as e:
        raise SystemExit("openEMS's Python modules are not importable (%s); build them with "
                         "openEMS-Project's update_openEMS.sh --python" % e)


def _frequencies(fmax, n=400):
    return [fmax * (k + 1) / n for k in range(n)]


def parse_stats(text):
    """openEMS's own statistics (Run(..., dump_statistics=True) writes openEMS_stats.txt):
    one value per line, then '% name'. Returns cells, timestep_s, steps, solve_s and
    mcells_per_s; fields it did not write are left out."""
    names = {"number of cells": ("cells", int), "timestep (s)": ("timestep_s", float),
             "number of iterations": ("steps", int), "simulation time (s)": ("solve_s", float),
             "speed (cells/s)": ("cells_per_s", float)}
    out = {}
    for line in text.splitlines():
        if "%" not in line:
            continue
        value, name = line.split("%", 1)
        key = names.get(name.strip())
        if key:
            out[key[0]] = key[1](float(value))
    if "cells_per_s" in out:
        out["mcells_per_s"] = out.pop("cells_per_s") / 1e6
    return out


def run_timing(stats_text, wall_s, max_steps=None):
    """The timing record of one run. EMSIM_DEVICE names the device (e.g. laptop-avx2;
    default: the engine) and EMSIM_ALONGSIDE the devices solving at the same time
    (comma-separated, empty when it ran alone): what the split planner (emsplan.py)
    builds its profile from. No host name is recorded."""
    engine = os.environ.get("OPENEMS_ENGINE", "fastest")
    t = {"engine": engine,
         "device": os.environ.get("EMSIM_DEVICE") or engine,
         "alongside": sorted(x for x in os.environ.get("EMSIM_ALONGSIDE", "").split(",") if x),
         "wall_s": round(wall_s, 3)}
    t.update(parse_stats(stats_text))
    if max_steps and t.get("steps", 0) >= max_steps:
        t["hit_step_limit"] = True
    return t


END_DB = -50          # the energy decay at which a run stops; see DIELECTRIC_LOSS
MAX_STEPS = 600000
# "none": a lossless substrate. "conductivity": tan delta as a constant conductivity, exact
# only at fmax / 2. A constant conductivity is a DC leakage path between nets on opposite
# faces: below tan delta * fmax / 2 it outweighs their capacitive coupling and sets a
# floor under it (on the SP2 daughterboard, 10 dB at 10 MHz). Stopping at -25 dB left
# the board's slow ringing in the record and raised the floor 5-7 dB more; at -50 dB the
# solve agrees with -75 dB within 0.6 dB (docs/progress.md, 2026-12-30).
DIELECTRIC_LOSS = "none"


def solve(geo, nets, ground, workdir, fmax=5e9, res=0.1, air=3.0, max_steps=MAX_STEPS,
          end_criteria=10 ** (END_DB / 10), excite=None, dielectric_loss=DIELECTRIC_LOSS):
    """Run openEMS: one run per net, its first port excited, every port loaded with 50 ohm.
    nets: {name: [near_pad, far_pad]}. Returns {"settings", "ports", "runs": {net:
    {"f": [...], "s": {port: [(re, im), ...]}}}}"""
    if dielectric_loss not in ("none", "conductivity"):
        raise ValueError("dielectric_loss is 'none' or 'conductivity', not %r" % dielectric_loss)
    _openems()
    import numpy as np
    from CSXCAD import ContinuousStructure
    from openEMS import openEMS

    st = geo["stackup"]
    workdir = os.path.abspath(workdir)     # openEMS changes into each run's directory
    refs = [ground] if isinstance(ground, str) else list(ground)
    # Only the modelled nets and the reference copper: any other net (a supply rail held
    # by decoupling capacitors that are not modelled) would be a floating, lossless island
    # that rings for tens of nanoseconds. What is left out is listed in the result.
    keep = set(nets) | set(refs)
    dropped = sorted({c["net"] for c in geo["copper"] if c["net"] not in keep} - {None, ""})
    copper = [c for c in geo["copper"] if c["net"] in keep]
    barrels = [b for b in geo["barrels"] if b["net"] in keep]
    ports = []
    for net, (near, far) in nets.items():
        for end, ref in (("near", near), ("far", far)):
            p = port(geo, ref, ground)
            p.update({"net": net, "end": end})
            ports.append(p)
    x0, y0, x1, y1 = geo["outline"]
    f = _frequencies(fmax)
    runs = {}
    order = [n for n in nets if excite is None or n in excite]
    for net in order:
        path = os.path.join(workdir, net)
        os.makedirs(path, exist_ok=True)
        fdtd = openEMS(NrTS=max_steps, EndCriteria=end_criteria)
        fdtd.SetGaussExcite(fmax / 2, fmax / 2)
        fdtd.SetBoundaryCond(["PML_8"] * 6)
        csx = ContinuousStructure()
        fdtd.SetCSX(csx)
        grid = csx.GetGrid()
        grid.SetDeltaUnit(1e-3)
        fr4 = csx.AddMaterial("substrate", epsilon=st["epsilon_r"],
                              kappa=(st["loss_tangent"] * 2 * math.pi * (fmax / 2)
                                     * 8.854187817e-12 * st["epsilon_r"])
                              if dielectric_loss == "conductivity" else 0.0)
        fr4.AddBox([x0, y0, 0.0], [x1, y1, st["h"]], priority=0)
        cu = csx.AddMetal("copper")
        for c in copper:
            pts = np.array(c["poly"]).T
            cu.AddPolygon(pts, "z", st["z"][c["layer"]], priority=10)
        for b in barrels:
            cu.AddCylinder([b["x"], b["y"], 0.0], [b["x"], b["y"], st["h"]], b["r"], priority=10)
        for r in geo.get("references", []):
            if r.get("layer"):
                continue        # a single-layer sheet: already among the copper polygons
            bx0, by0, bx1, by1 = r["box"]
            cu.AddBox([bx0, by0, 0.0], [bx1, by1, st["h"]], priority=10)
        objs = []
        for i, p in enumerate(ports):
            on = p["net"] == net and p["end"] == "near"
            (sx, sy), (ex, ey) = p["start"], p["stop"]
            w = res      # one cell wide across the gap
            if p["dir"] == "x":
                a, b = [sx, sy - w / 2, p["z"]], [ex, sy + w / 2, p["z"]]
            else:
                a, b = [sx - w / 2, sy, p["z"]], [sx + w / 2, ey, p["z"]]
            objs.append(fdtd.AddLumpedPort(i + 1, 50, a, b, p["dir"], 1.0 if on else 0.0,
                                           priority=20))
        xs = list(np.arange(x0 - air, x1 + air + res / 2, res))
        ys = list(np.arange(y0 - air, y1 + air + res / 2, res))
        zs = [-air, -air / 2, -1.0, -0.4, 0.0] + \
            [st["h"] * k / 4 for k in range(1, 4)] + \
            [st["h"], st["h"] + 0.4, st["h"] + 1.0, st["h"] + air / 2, st["h"] + air]
        for p in ports:
            xs += [p["start"][0], p["stop"][0]]
            ys += [p["start"][1], p["stop"][1]]
        grid.AddLine("x", xs)
        grid.AddLine("y", ys)
        grid.AddLine("z", zs)
        grid.SmoothMeshLines("x", res)
        grid.SmoothMeshLines("y", res)
        grid.SmoothMeshLines("z", st["h"] / 4, ratio=1.4)
        t0 = time.time()
        fdtd.Run(path, cleanup=True, verbose=0, dump_statistics=True)
        stats = os.path.join(path, "openEMS_stats.txt")
        timing = run_timing(open(stats).read() if os.path.exists(stats) else "", time.time() - t0,
                            max_steps)
        exc = [o for o, p in zip(objs, ports) if p["net"] == net and p["end"] == "near"][0]
        for o in objs:
            o.CalcPort(path, np.array(f), ref_impedance=50)
        inc = exc.uf_inc
        s = {}
        for o, p in zip(objs, ports):
            sij = o.uf_ref / inc
            s["%s.%s" % (p["net"], p["end"])] = [(float(v.real), float(v.imag)) for v in sij]
        runs[net] = {"f": f, "s": s, "engine": timing["engine"], "timing": timing}
    return {"settings": {"fmax_hz": fmax, "res_mm": res, "air_mm": air, "max_steps": max_steps,
                         "end_criteria": end_criteria,
                         "end_db": round(10 * math.log10(end_criteria), 3),
                         "dielectric_loss": dielectric_loss, "boundary": "PML_8",
                         "excitation": "Gaussian, f0 = fc = fmax / 2",
                         "port_impedance_ohm": 50, "reference_nets": refs,
                         "nets_not_modelled": dropped,
                         "reference_boxes": geo.get("references", [])},
            "ports": ports, "runs": runs}


# ---------------------------------------------------------------------------------------
# Reduction: what the pin model and the fault campaigns use


def _db(re_im):
    m = math.hypot(*re_im)
    return 20 * math.log10(m) if m > 0 else -300.0


def _at(f, values, fq):
    """The value at the frequency nearest fq"""
    i = min(range(len(f)), key=lambda k: abs(f[k] - fq))
    return values[i], f[i]


def group_delay(f, s, f_lo, f_hi):
    """Median group delay -d(phase)/d(omega) of s between f_lo and f_hi, s (seconds)"""
    ph = [math.atan2(im, re) for re, im in s]
    unwrapped = [ph[0]]
    for p in ph[1:]:
        d = p - unwrapped[-1]
        d -= 2 * math.pi * round(d / (2 * math.pi))
        unwrapped.append(unwrapped[-1] + d)
    vals = []
    for k in range(1, len(f)):
        if f_lo <= f[k] <= f_hi:
            vals.append(-(unwrapped[k] - unwrapped[k - 1]) / (2 * math.pi * (f[k] - f[k - 1])))
    if not vals:
        raise ValueError("no frequencies between %g and %g Hz" % (f_lo, f_hi))
    vals.sort()
    return vals[len(vals) // 2]


def line_params(f, s11, s21, band, z_ref=50.0):
    """Z0 (ohm) and one-way delay td (s) of a net taken as a uniform line between z_ref
    ports, from its S11 and S21 (Nicolson-Ross style inversion: K = (S11^2 - S21^2 + 1) /
    2 S11, Gamma = K -+ sqrt(K^2 - 1) with |Gamma| <= 1, P = (S11 + S21 - Gamma) / (1 -
    (S11 + S21) Gamma), Z0 = z_ref (1 + Gamma) / (1 - Gamma), td = -arg(P) / omega with the
    phase unwrapped over frequency). Medians over band. The net's pads, vias and the
    ports' own inductance are folded into the line, so these are effective values."""
    import cmath
    z0s, phases, fs = [], [], []
    for fk, a, b in zip(f, s11, s21):
        if not band[0] <= fk <= band[1]:
            continue
        s1, s2 = complex(*a), complex(*b)
        if abs(s1) < 1e-6:
            continue
        k = (s1 * s1 - s2 * s2 + 1) / (2 * s1)
        r = cmath.sqrt(k * k - 1)
        g = k + r if abs(k + r) <= 1 else k - r
        pp = (s1 + s2 - g) / (1 - (s1 + s2) * g)
        z0s.append((z_ref * (1 + g) / (1 - g)).real)
        phases.append(cmath.phase(pp))
        fs.append(fk)
    if len(fs) < 3:
        raise ValueError("fewer than three frequencies in %s" % (band,))
    un = [phases[0]]
    for ph in phases[1:]:
        d = ph - un[-1]
        d -= 2 * math.pi * round(d / (2 * math.pi))
        un.append(un[-1] + d)
    # the line's phase is -omega td: fit through the origin (least squares)
    num = sum(-p * 2 * math.pi * fk for p, fk in zip(un, fs))
    den = sum((2 * math.pi * fk) ** 2 for fk in fs)
    z0s.sort()
    return {"z0_ohm": z0s[len(z0s) // 2], "td_s": num / den, "band_hz": list(band),
            "points": len(fs)}


def reduce(result, report_hz=(200e6, 500e6, 1e9), delay_band=(200e6, 1.5e9)):
    """Per net: insertion and return loss at report_hz, group delay over delay_band; per
    pair: near- and far-end coupling. Frequencies are taken as the nearest solved point."""
    out = {}
    for net, run in result["runs"].items():
        f, s = run["f"], run["s"]
        near, far = s["%s.near" % net], s["%s.far" % net]
        row = {"s11_db": {}, "s21_db": {}, "coupling_db": {}}
        for fq in report_hz:
            v, fs = _at(f, near, fq)
            row["s11_db"]["%g" % fs] = round(_db(v), 2)
            v, fs = _at(f, far, fq)
            row["s21_db"]["%g" % fs] = round(_db(v), 2)
        row["group_delay_50ohm_s"] = group_delay(f, far, *delay_band)
        line = line_params(f, near, far, delay_band)
        line["c_f"] = line["td_s"] / line["z0_ohm"]
        line["l_h"] = line["td_s"] * line["z0_ohm"]
        row["line"] = line
        for other in result["runs"].keys() | {k.rsplit(".", 1)[0] for k in s}:
            if other == net or "%s.near" % other not in s:
                continue
            c = {"near": {}, "far": {}}
            for end in ("near", "far"):
                for fq in report_hz:
                    v, fs = _at(f, s["%s.%s" % (other, end)], fq)
                    c[end]["%g" % fs] = round(_db(v), 2)
            row["coupling_db"][other] = c
        out[net] = row
    return out


def merge(results):
    """One result from several solves of the same model that excited different nets (for
    example one process per engine, run at the same time). Inputs, settings and ports must
    be the same; each net may come from one result only. Raises ValueError otherwise."""
    if not results:
        raise ValueError("nothing to merge")
    first = results[0]
    out = {"inputs": first.get("inputs"), "settings": first["settings"], "ports": first["ports"],
           "runs": {}, "merged_from": []}
    for i, r in enumerate(results):
        for key in ("inputs", "settings", "ports"):
            if r.get(key) != first.get(key):
                raise ValueError("result %d differs from result 0 in %s: not the same model" % (i, key))
        for net, run in r["runs"].items():
            if net in out["runs"]:
                raise ValueError("net %s is in more than one result" % net)
            out["runs"][net] = run
        out["merged_from"].append({"runs": sorted(r["runs"]),
                                   "engines": sorted({run.get("engine", "?") for run in r["runs"].values()})})
    return out


def pin_board(reduced, pins, source):
    """la/pinsim.py's board JSON: per pin its net's line capacitance (c_trace, td / Z0) and
    one-way delay (delay_s). pins: {"GPIO9": "SP2_CLK", ...}"""
    out = {"source": source, "pins": {}}
    for pin, net in pins.items():
        if net not in reduced:
            raise ValueError("no result for net %s (pin %s)" % (net, pin))
        line = reduced[net]["line"]
        out["pins"][pin] = {"c_trace": line["c_f"], "delay_s": line["td_s"]}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board")
    ap.add_argument("--net", action="append", default=[],
                    help="NAME=NEAR_PAD,FAR_PAD, e.g. SP2_CLK=J1.4,J2.4 (repeat)")
    ap.add_argument("--ground", required=True,
                    help="the reference copper's net, or several comma-separated")
    ap.add_argument("--reference", action="append", default=[],
                    help="NET:x0,y0,x1,y1[:LAYER] extra reference copper (mm): through the "
                         "board on both layers, or a sheet on LAYER only (repeat)")
    ap.add_argument("--fmax", type=float, default=5e9)
    ap.add_argument("--res", type=float, default=0.1, help="mesh cell, mm")
    ap.add_argument("--workdir", default="emsim-work")
    ap.add_argument("--excite", help="only these nets (comma-separated)")
    ap.add_argument("--end-db", type=float, default=END_DB,
                    help="stop a run when its energy has fallen this far (default %(default)s dB)")
    ap.add_argument("--max-steps", type=int, default=MAX_STEPS)
    ap.add_argument("--dielectric-loss", choices=("none", "conductivity"), default=DIELECTRIC_LOSS,
                    help="'conductivity' adds a DC leakage path; see the README")
    ap.add_argument("--geometry", help="write the extracted geometry and ports and stop")
    ap.add_argument("--out", help="the JSON result (raw S-parameters and the reduction)")
    ap.add_argument("--result", help="reduce a saved --out result again instead of solving")
    ap.add_argument("--merge", nargs="+", metavar="RESULT",
                    help="merge saved --out results of one model whose runs excited different nets, then reduce")
    ap.add_argument("--pins", help="GPIO=NET pairs for --board-json, comma-separated")
    ap.add_argument("--board-json", help="write la/pinsim.py's per-pin c_trace and delay_s")
    a = ap.parse_args()
    nets = {}
    for spec in a.net:
        name, pads = spec.split("=", 1)
        near, far = pads.split(",")
        nets[name] = [near, far]
    geo = board(a.board)
    for spec in a.reference:
        parts = spec.split(":")
        add_reference(geo, parts[0], *[float(v) for v in parts[1].split(",")],
                      layer=parts[2] if len(parts) > 2 else None)
    a.ground = a.ground.split(",")
    for k in ("out", "geometry", "workdir", "result", "board_json"):        # openEMS changes the working directory
        if getattr(a, k):
            setattr(a, k, os.path.abspath(getattr(a, k)))
    if a.merge:
        a.merge = [os.path.abspath(m) for m in a.merge]
    if a.geometry:
        ports = {n: [port(geo, p, a.ground) for p in pads] for n, pads in nets.items()}
        json.dump({"sha256": geo["sha256"], "stackup": geo["stackup"],
                   "references": geo.get("references", []),
                   "outline": geo["outline"], "ports": ports,
                   "copper_items": len(geo["copper"]), "barrels": len(geo["barrels"])},
                  open(a.geometry, "w"), indent=1)
        print(json.dumps(ports, indent=1))
        return 0
    if a.result or a.merge:
        paths = [a.result] if a.result else a.merge
        loaded = [json.load(open(p)) for p in paths]
        for p, r in zip(paths, loaded):
            if r["inputs"]["sha256"] != geo["sha256"]:
                raise SystemExit("%s was solved for another version of the board" % p)
        try:
            res = merge(loaded) if a.merge else loaded[0]
        except ValueError as e:
            raise SystemExit("--merge: %s" % e)
        res.pop("reduced", None)
    else:
        res = solve(geo, nets, a.ground, a.workdir, a.fmax, a.res, max_steps=a.max_steps,
                    end_criteria=10 ** (a.end_db / 10),
                    excite=a.excite.split(",") if a.excite else None,
                    dielectric_loss=a.dielectric_loss)
        res["inputs"] = {"board": os.path.basename(a.board), "sha256": geo["sha256"],
                         "ground": a.ground, "nets": nets}
    res["reduced"] = reduce(res)
    if a.board_json:
        pins = dict(kv.split("=", 1) for kv in (a.pins or "").split(",") if kv)
        src = "kicad/emsim.py on %s (sha256 %s)" % (res["inputs"]["board"], geo["sha256"][:12])
        json.dump(pin_board(res["reduced"], pins, src), open(a.board_json, "w"), indent=1)
    text = json.dumps(res, indent=1)
    if a.out:
        open(a.out, "w").write(text + "\n")
    print(json.dumps(res["reduced"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
