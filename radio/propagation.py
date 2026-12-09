"""Path loss and fading for the air hub's environment (environment.py).

Each model is a function from a frequency (Hz) and a geometry (metres) to a basic
transmission loss (dB), and refuses (Refusal) outside the range its source states:
nothing is extrapolated. Ported from circuitRF's RfCore/Propagation (MIT licence,
Copyright (c) 2026 potatobeanradio; https://github.com/potatobeanradio/circuitRF,
src/RfCore/Propagation/SimpleModels.cs and ItuP1238.cs at 521fa9ce), whose models name
their documents and refuse the same way.

  free_space   ITU-R P.525: 20 log10(4 pi d / lambda)
  log_distance free space to d0 (1 m), then 10 n log10(d / d0)
  itu_p1238    ITU-R P.1238-13 (09/2025), indoor, site-general (Table 2):
               Lb = 10 alpha log10(d) + beta + 10 gamma log10(f/GHz), per environment and
               line of sight, each row valid over its frequency and distance ranges; stations
               on different floors add the floor penetration loss Lf(n) of Table 5.
               The coefficients are circuitRF's transcription of the recommendation; they
               have not been checked against the ITU text here.
  two_ray      direct and flat-ground reflected rays with the Fresnel reflection coefficient
               of a ground of relative permittivity eps_r and conductivity sigma (S/m)

Fading (small scale, per packet): rician with a K factor (dB) or rayleigh (K = -inf): the
received power is multiplied by |h|^2, h = sqrt(K/(K+1)) + sqrt(1/(K+1)) CN(0, 1), mean 1.
"""
import cmath
import math

C = 299_792_458.0


class Refusal(ValueError):
    """A model asked for a value outside the range its source states."""


def _range(model, what, value, lo, hi, unit):
    if not (lo <= value <= hi):
        raise Refusal("%s: %s must be between %g and %g %s; it is %g %s"
                      % (model, what, lo, hi, unit, value, unit))


def _positive(model, what, value, unit):
    if not value > 0:
        raise Refusal("%s: %s must be greater than 0 %s; it is %g" % (model, what, unit, value))


def free_space_db(freq_hz, d_m):
    _positive("free_space", "the frequency", freq_hz, "Hz")
    _positive("free_space", "the distance", d_m, "m")
    return 20 * math.log10(4 * math.pi * d_m * freq_hz / C)


def log_distance_db(freq_hz, d_m, exponent, d0_m=1.0):
    """Free space at d0, then the exponent beyond it. Closer than d0 it is the loss at d0, as
    the hub has always done (circuitRF gives free space there; inside 1 m either is rough)."""
    _positive("log_distance", "the exponent", exponent, "")
    return free_space_db(freq_hz, d0_m) + 10 * exponent * math.log10(max(d_m, d0_m) / d0_m)


# ITU-R P.1238-13 Table 2 (as circuitRF transcribes it):
# (environment, line of sight) -> (f_lo GHz, f_hi GHz, d_lo m, d_hi m, alpha, beta, gamma, sigma dB)
P1238 = {
    ("office", True): (0.3, 294.0, 2, 27, 1.47, 34.17, 2.08, 3.68),
    ("office", False): (0.3, 255.0, 4, 30, 2.39, 30.13, 2.40, 5.01),
    ("corridor", True): (0.3, 300.0, 2, 160, 1.57, 29.46, 2.24, 3.77),
    ("corridor", False): (0.625, 159.0, 3, 94, 2.78, 28.62, 2.54, 7.58),
    ("industrial", True): (0.625, 294.0, 2, 102, 2.27, 24.79, 2.10, 2.62),
    ("industrial", False): (0.625, 255.0, 3, 110, 2.80, 23.55, 2.16, 5.70),
    ("conference", True): (0.45, 300.0, 2, 21, 1.56, 30.47, 2.23, 2.92),
    ("conference", False): (0.45, 159.0, 4, 25, 1.40, 39.53, 2.37, 3.33),
}


def p1238_floor_loss_db(building, freq_hz, floors):
    """Table 5's floor penetration loss factor Lf(n), or None where it gives none."""
    if floors <= 0:
        return 0.0
    f = freq_hz / 1e9
    near = lambda g: abs(f - g) <= 0.05 * g            # noqa: E731
    band182 = 1.8 * 0.95 <= f <= 2.0 * 1.05
    if building == "commercial":
        return 6 + 3 * (floors - 1) if band182 else None
    if building in ("residential", "apartment", "house") and band182:
        return 4.0 * floors
    if building == "apartment" and (near(2.4) or near(5.2)):
        return (10 if near(2.4) else 13) if floors == 1 else None
    if building == "house" and (near(2.4) or near(5.2)):
        return (5 if near(2.4) else 7) if floors == 1 else None
    if building == "residential" and (near(2.4) or near(5.2)):
        raise Refusal("itu_p1238: at %g GHz Table 5 gives a residential floor loss for an "
                      "apartment and for a house: say building apartment or house, or floor_loss_db" % f)
    # Office, and a residential building where Table 5 states none (P.1238 says: the office value)
    if band182:
        return 15 + 4 * (floors - 1)
    if near(0.9):
        return {1: 9, 2: 19, 3: 24}.get(floors)
    if near(2.4):
        return 14 if floors == 1 else None
    if near(3.5):
        return {1: 18, 2: 26}.get(floors)
    if near(5.2):
        return 16 if floors == 1 else None
    if near(5.8):
        return {1: 22, 2: 28}.get(floors)
    return None


def p1238_db(freq_hz, d_m, environment="office", los=True, floors=0, building="office",
             floor_loss_db=None):
    """Returns (loss dB, the row's shadowing sigma dB)."""
    key = (environment, bool(los))
    if key not in P1238:
        raise Refusal("itu_p1238: the environment must be office, corridor, industrial or "
                      "conference; it is %r" % environment)
    flo, fhi, dlo, dhi, alpha, beta, gamma, sigma = P1238[key]
    row = "%s %s" % (environment, "line of sight" if los else "non-line-of-sight")
    _range("itu_p1238", "the frequency (%s)" % row, freq_hz / 1e9, flo, fhi, "GHz")
    _range("itu_p1238", "the 3D distance (%s)" % row, d_m, dlo, dhi, "m")
    if floors < 0:
        raise Refusal("itu_p1238: the floor count must not be negative; it is %d" % floors)
    loss = 10 * alpha * math.log10(d_m) + beta + 10 * gamma * math.log10(freq_hz / 1e9)
    if floors > 0:
        lf = floor_loss_db if floor_loss_db is not None else p1238_floor_loss_db(building, freq_hz, floors)
        if lf is None:
            raise Refusal("itu_p1238: Table 5 gives no floor loss for %d floor(s) of a %s "
                          "building at %g GHz; state floor_loss_db" % (floors, building, freq_hz / 1e9))
        loss += lf
    return loss, sigma


def fresnel_reflection(freq_hz, grazing_rad, eps_r, sigma_s_m, polarization="vertical"):
    eps0 = 8.8541878128e-12
    ec = complex(eps_r, -sigma_s_m / (2 * math.pi * freq_hz * eps0))
    s, c = math.sin(grazing_rad), math.cos(grazing_rad)
    root = cmath.sqrt(ec - c * c)
    if polarization == "horizontal":
        return (s - root) / (s + root)
    return (ec * s - root) / (ec * s + root)


def two_ray_db(freq_hz, d2_m, h_tx, h_rx, eps_r=15.0, sigma_s_m=0.005, polarization="vertical"):
    """Direct and ground-reflected rays over flat ground (defaults: average ground)."""
    for what, v in (("the frequency", freq_hz), ("the horizontal distance", d2_m),
                    ("the transmit height", h_tx), ("the receive height", h_rx)):
        _positive("two_ray", what, v, "")
    if not eps_r >= 1:
        raise Refusal("two_ray: the ground's relative permittivity must be at least 1; it is %g" % eps_r)
    if sigma_s_m < 0:
        raise Refusal("two_ray: the ground's conductivity must not be negative; it is %g S/m" % sigma_s_m)
    lam = C / freq_hz
    k = 2 * math.pi / lam
    r1 = math.hypot(d2_m, h_tx - h_rx)
    r2 = math.hypot(d2_m, h_tx + h_rx)
    psi = math.atan2(h_tx + h_rx, d2_m)
    g = fresnel_reflection(freq_hz, psi, eps_r, sigma_s_m, polarization)
    total = cmath.rect(1 / r1, -k * r1) + g * cmath.rect(1 / r2, -k * r2)
    return -20 * math.log10(lam / (4 * math.pi) * abs(total))


def fading_db(rng, kind, k_db=None):
    """A packet's small-scale fading, dB (mean power 1): Rician with K (dB), or Rayleigh."""
    if kind in (None, "none"):
        return 0.0
    if kind == "rayleigh":
        k = 0.0
    elif kind == "rician":
        if k_db is None:
            raise Refusal("fading: rician needs k_db")
        k = 10 ** (k_db / 10)
    else:
        raise Refusal("fading: the kind must be none, rician or rayleigh; it is %r" % kind)
    los = math.sqrt(k / (k + 1))
    s = math.sqrt(1 / (k + 1) / 2)
    h = complex(los + rng.gauss(0, s), rng.gauss(0, s))
    return 10 * math.log10(max(abs(h) ** 2, 1e-12))
