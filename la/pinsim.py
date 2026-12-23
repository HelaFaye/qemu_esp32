"""What a logic analyzer sees on a pin, from what drives it: the analog side of a capture.

The emulator records each pin's level, and with the GPIO model's la-drive its drive
(GPIOn.oe: 1 while something drives the pad) and the chip's own pull (GPIOn.pull: 1 up, 0
down, z none). A real pin is a capacitance (the pad, the wire, the analyzer's input) that
the driver charges through its output resistance, or, when nothing drives it, the pull
resistors do, slowly. This module draws that and says where the analyzer's input
threshold is crossed: a driven edge is a few ns late, a pulled one (open drain, an I2C
line on the internal pull-ups) can be microseconds late.

The pin's network between two events (a level, drive or pull change) is linear: its
Thevenin equivalent (Vt through Rt) charges C, v(t) = Vt + (v0 - Vt) exp(-(t - t0)/(Rt C)),
and a threshold crossing has a closed form. No general circuit solver is needed for a pin
on its own. (The picture of a pin, a source behind an output resistance, pull resistors,
an input threshold with hysteresis, follows how BetterSPICE models an MCU's GPIO block;
this is a separate implementation, and none of its code.)

The board and the analyzer (`Board`, from JSON or the defaults): every value is an
assumption until a real capture fits it (la.py fit), each named with where it came from.
"""
import json
import math

from capture import Capture

# The defaults: an ESP32-S3 SuperMini with a cheap Cypress FX2 analyzer on short wires.
DEFAULTS = {
    "vdd": 3.3,                 # V: the S3's VDD3P3_CPU
    # Ohm: the S3's internal pull resistors, the typical value Espressif gives for its
    # chips' GPIO pulls (45 kOhm); not measured on this board
    "r_pull_internal": 45e3,
    # Ohm: a pin's driver at its default drive strength, about 3.3 V over a few tens of mA:
    # an estimate; it matters little (tau = 40 Ohm x 15 pF = 0.6 ns)
    "r_drive": 40.0,
    # F: pad (a few pF), 10-20 cm of jumper wire and the analyzer's input; an estimate
    "c_pin": 15e-12,
    # V: where the analyzer's input switches. The CY7C68013A's inputs are LVTTL (VIL 0.8 V,
    # VIH 2.0 V); a typical LVTTL input switches near 1.4 V. Hysteresis 0: none assumed
    "threshold": 1.4,
    "hysteresis": 0.0,
    # F: the board's trace from the chip to the probe point, added to c_pin; per pin, from
    # kicad/rfcheck.py --board-json (circuitRF's Z0 and length)
    "c_trace": 0.0,
    # s: the trace's one-way propagation delay from the pad to the probe point, added to
    # every edge after the first; per pin, from kicad/emsim.py --board-json (openEMS: the
    # net's effective td). Its line capacitance td / Z0 comes as c_trace with it
    "delay_s": 0.0,
    # per-pin overrides and the board's own resistors: {"GPIO9": {"r_up": 4700}, ...}
    "pins": {},
}


class Board:
    def __init__(self, cfg=None):
        c = dict(DEFAULTS)
        c.update(cfg or {})
        self.cfg = c

    @classmethod
    def load(cls, paths):
        """From a JSON file, or several comma-separated (later ones win; their pins merge
        pin by pin: e.g. your board's pull-ups and kicad/rfcheck.py's c_trace)"""
        cfg = {"pins": {}}
        for path in filter(None, (paths or "").split(",")):
            more = json.load(open(path))
            for pin, vals in more.pop("pins", {}).items():
                cfg["pins"].setdefault(pin, {}).update(vals)
            cfg.update(more)
        return cls(cfg)

    def pin(self, name):
        """One pin's values: the board-wide ones with its overrides"""
        c = {k: v for k, v in self.cfg.items() if k != "pins"}
        c.update(self.cfg.get("pins", {}).get(name, {}))
        return c


def thevenin(level, oe, pull, p):
    """(Vt, Rt) of the pin's network: the driver when oe, else the pulls; Rt None when
    nothing holds the pin (it floats and keeps its charge)"""
    vdd = p["vdd"]
    g = 0.0
    i = 0.0
    def add(v, r):
        nonlocal g, i
        if r and r > 0:
            g += 1.0 / r
            i += v / r
    if oe:
        add(vdd if level else 0.0, p["r_drive"])
    if pull == 1:
        add(vdd, p["r_pull_internal"])
    elif pull == 0:
        add(0.0, p["r_pull_internal"])
    add(vdd, p.get("r_up"))
    add(0.0, p.get("r_down"))
    if g == 0:
        return None, None
    return i / g, 1.0 / g


def crossing(v0, vt, tau, vx):
    """The time from now at which v, relaxing from v0 to vt with time constant tau, passes
    vx, or None if it doesn't"""
    if tau is None or not (min(v0, vt) < vx < max(v0, vt)):
        return None                             # moving away, or reaching it only at infinity
    return tau * math.log((v0 - vt) / (vx - vt))


def has_drive(cap):
    """Does the capture carry the GPIO model's drive wires (la-drive)?"""
    return any(n.endswith(".oe") for n in cap.names)


def pin_events(cap, name):
    """The pin's (time, level, oe, pull) at every change of any of the three wires;
    without drive wires, the pin is taken as driven throughout"""
    wires = [cap.changes[name],
             cap.changes.get(name + ".oe", [(0.0, 1)]),
             cap.changes.get(name + ".pull", [(0.0, 2)])]
    merged = sorted((t, w, v) for w, ch in enumerate(wires) for t, v in ch)
    state = [ch[0][1] for ch in wires]
    out = []
    for t, w, v in merged:                    # one sweep; changes at one time make one event
        state[w] = v
        if out and out[-1][0] == t:
            out[-1] = (t, *state)
        else:
            out.append((t, *state))
    return out


def simulate_pin(cap, name, board, end=None):
    """The analyzer's view of one pin: its changes [(t, level)], the first at t = 0"""
    p = board.pin(name)
    c = p["c_pin"] + p.get("c_trace", 0.0)
    hi = p["threshold"] + p["hysteresis"] / 2
    lo = p["threshold"] - p["hysteresis"] / 2
    ev = pin_events(cap, name)
    end = cap.duration if end is None else end
    # The start: settled where the first state's network puts it (a floating pin: its level)
    t0, level, oe, pull = ev[0]
    vt, rt = thevenin(level, oe, pull, p)
    v = vt if vt is not None else (p["vdd"] if level else 0.0)
    seen = 1 if v >= p["threshold"] else 0
    out = [(0.0, seen)]
    for k, (t, level, oe, pull) in enumerate(ev):
        vt, rt = thevenin(level, oe, pull, p)
        t_next = ev[k + 1][0] if k + 1 < len(ev) else end
        tau = rt * c if rt is not None else None
        # Already past the threshold (a state that started there): the analyzer sees it now
        if (seen == 0 and v >= hi) or (seen == 1 and v <= lo):
            seen = 1 - seen
            out.append((t, seen))
        # Threshold crossings in [t, t_next): relaxing is monotonic, so at most one
        if tau is not None:
            target = hi if seen == 0 else lo
            dt = crossing(v, vt, tau, target)
            if dt is not None and t + dt < t_next:
                seen = 1 - seen
                out.append((t + dt, seen))
            v = vt + (v - vt) * math.exp(-(t_next - t) / tau)
    delay = p.get("delay_s", 0.0) or 0.0
    if delay:
        out = [out[0]] + [(min(t + delay, end), lv) for t, lv in out[1:]]
    return out


def simulate(cap, board, names=None):
    """The whole capture as the analyzer would record it: each GPIOn's analog edges at the
    threshold; the drive and pull wires dropped"""
    names = names or [n for n in cap.names if "." not in n]
    changes = {n: simulate_pin(cap, n, board) for n in names}
    return Capture(names, changes, cap.duration)
