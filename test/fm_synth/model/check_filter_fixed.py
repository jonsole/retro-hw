"""The integer filter against the floating-point one: the same input through both.

Reported: the difference's energy against the output's (dB), the worst difference in output
LSBs (rounding alone is 0.5), and the peak. Cases: a saw through
a low-pass, the extremes of cutoff and resonance, a very quiet input at the lowest cutoff (where
an integer filter can stick), and a full-scale chord at the highest resonance (where it saturates).
"""
import math
from fm_synth_model import Filt, FiltRef, FS


def saw(f, amp, n):
    return [int(amp * (2 * ((f * i / FS) % 1) - 1)) for i in range(n)]


def run(name, x, fmix, cut, res):
    w = [fmix, cut, res, 0xFF0F, 0, 0]
    a, b = Filt(), FiltRef()
    ya = [a.step(w, v, 0) for v in x]
    yb = [b.step(w, v, 0) for v in x]
    e = sum((p - q) ** 2 for p, q in zip(ya, yb))
    t = sum(q * q for q in yb) or 1
    worst = max(abs(p - q) for p, q in zip(ya, yb))
    print("%-44s %7.1f dB   worst %7.2f LSB   peak %6d" % (name, 10 * math.log10(max(e, 1e-9) / t), worst, max(map(abs, ya))))


N = FS
run("saw 220 Hz, low-pass, cutoff 900, res 2", saw(220, 20000, N), 0x00F, 900, 2)
run("saw 220 Hz, band-pass, cutoff 1200, res 10", saw(220, 4000, N), 0x0F0, 1200, 10)
run("saw 220 Hz, high-pass, cutoff 1500, res 5", saw(220, 20000, N), 0xF00, 1500, 5)
run("saw 110 Hz, low-pass, cutoff 2047, res 15", saw(110, 2000, N), 0x00F, 2047, 15)
run("saw 55 Hz, low-pass, cutoff 0, res 15", saw(55, 2000, N), 0x00F, 0, 15)
run("quiet saw (amplitude 40), cutoff 0, res 0", saw(55, 40, N), 0x00F, 0, 0)
run("quiet saw (amplitude 40), cutoff 600, res 8", saw(220, 40, N), 0x00F, 600, 8)
run("chord at 21 bits, cutoff 1100, res 15", [a + b + c for a, b, c in zip(saw(220, 300000, N), saw(277, 300000, N), saw(330, 300000, N))], 0x00F, 1100, 15)
