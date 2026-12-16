"""One sine operator: its level and how pure it is (Goertzel at the harmonics)."""
import math
from fm_synth_model import FmSynth, FS

s = FmSynth(nv=1)
f = 441.0                       # 100 cycles in 10,884 samples... use an exact period: 48000/441 = 108.84; use 480 Hz = 100 samples
f = 480.0
s.write(0, 7)                   # alg 7
s.write(1, round(f / FS * 2**24) & 0xFFFF); s.write(2, round(f / FS * 2**24) >> 16)
s.write(3, 64 | (64 << 8))
s.write(4, 0 | (1 << 3))        # sine, MULT 1
s.write(6, 255)                 # LEVEL 255
s.write(7, 0xFF0F)             # AR 15, DR 0 (hold), SL 15, RR 15
s.gate = 1
N = 48000
l, _ = s.render(N)
x = l[4800:]                    # past the attack
n = len(x)
def mag(k):
    w = 2 * math.pi * k * f / FS
    re = sum(v * math.cos(w * i) for i, v in enumerate(x))
    im = sum(v * math.sin(w * i) for i, v in enumerate(x))
    return 2 * math.hypot(re, im) / n
m1 = mag(1)
h = [mag(k) for k in range(2, 9)]
print("peak", max(abs(v) for v in x), "fundamental", round(m1))
print("worst harmonic: %.1f dB" % (20 * math.log10(max(h) / m1)))
