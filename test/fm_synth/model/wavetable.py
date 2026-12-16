"""What software does for the wavetables: one cycle of 256 samples from a list of harmonics.

    table = from_harmonics([1, 0.5, 0.33])       # harmonics 1, 2, 3
    load(synth, 4, table)                        # into table 4

A table with H harmonics played at f Hz has partials up to H x f: keep that under 24 kHz (make a
table with fewer harmonics for the high notes), or the top ones alias.
"""
import math


def from_harmonics(amps, phases=None, peak=32767):
    n = len(amps)
    ph = phases or [0.0] * n
    y = [sum(a * math.sin(2 * math.pi * (k + 1) * i / 256 + ph[k]) for k, a in enumerate(amps) if a) for i in range(256)]
    m = max(abs(v) for v in y) or 1.0
    return [round(v * peak / m) for v in y]


def guitar(n_harm, pluck=0.13, pickup=0.16):
    """A plucked string heard by a pickup: harmonic n is sin(n pi pluck) x sin(n pi pickup) / n.
    pluck and pickup are places along the string from the bridge, as fractions of its length:
    a harmonic with a node at either place is missing, which is most of a pickup's character."""
    return [math.sin(n * math.pi * pluck) * math.sin(n * math.pi * pickup) / n for n in range(1, n_harm + 1)]


def load(s, t, table):
    for i, v in enumerate(table):
        s.write_wt(t, i, v)
