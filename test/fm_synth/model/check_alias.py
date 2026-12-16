"""Aliasing from the per-voice distortion at 48 kHz.

A full-level sine goes through each shape at several drives. True harmonics of
the sine fall at k x f below 24 kHz; anything else in the spectrum is aliased
(or the sine ROM's own -86 dB). Reported: the energy off the harmonics against
the total, in dB.
"""
import cmath
import math
from fm_synth_model import FmSynth, FS

N = 16384


def fft(a):
    n = len(a)
    if n == 1:
        return a
    e, o = fft(a[0::2]), fft(a[1::2])
    t = [cmath.exp(-2j * math.pi * k / n) * o[k] for k in range(n // 2)]
    return [e[k] + t[k] for k in range(n // 2)] + [e[k] - t[k] for k in range(n // 2)]


def run(f, shape, drive, hi=0, os_=1):
    s = FmSynth(nv=1, os_=os_)
    fw = round(f / FS * 2 ** 24)
    s.write(0, 7); s.write(1, fw & 0xFFFF); s.write(2, fw >> 16); s.write(3, 64 | 64 << 8)
    s.write(20, 0 | shape << 2 | drive << 4 | hi << 8)
    s.write(4, 1 << 3); s.write(6, 255); s.write(7, 0xFF0F)
    s.gate = 1
    l, _ = s.render(4800 + N)
    x = l[4800:]
    w = [0.35875 - 0.48829 * math.cos(2 * math.pi * i / N) + 0.14128 * math.cos(4 * math.pi * i / N) - 0.01168 * math.cos(6 * math.pi * i / N) for i in range(N)]
    X = fft([a * b for a, b in zip(x, w)])
    p = [abs(c) ** 2 for c in X[:N // 2]]
    fa = fw / 2 ** 24 * FS
    on = set()
    k = 1
    while k * fa < FS / 2 - 100:
        c = round(k * fa * N / FS)
        on.update(range(c - 6, c + 7))
        k += 1
    tot = sum(p) or 1
    top = int(20000 * N / FS)          # only the audible band: above 20 kHz the filters' own transition lies
    off = sum(v for i, v in enumerate(p) if i not in on and 4 < i < top)
    return 10 * math.log10(max(off, 1e-9) / tot)


print("aliased energy below 20 kHz against the total, dB (lower is cleaner); columns: OS 1 / 2 / 4")
print("%-14s %-22s %-22s %-22s" % ("case", "733 Hz", "2.3 kHz", "5.4 kHz"))
CASES = (("soft  d9", 0, 9, 0), ("soft  d15 HI", 0, 15, 1), ("hard  d15 HI", 1, 15, 1),
         ("fold  d9", 2, 9, 0), ("fold  d15 HI", 2, 15, 1), ("asym  d15 HI", 3, 15, 1))
for name, sh, d, hi in CASES:
    cols = []
    for f in (733.3, 2347.9, 5381.7):
        cols.append(" / ".join("%6.1f" % run(f, sh, d, hi, o) for o in (1, 2, 4)))
    print("%-14s %-22s %-22s %-22s" % ((name,) + tuple(cols)))
