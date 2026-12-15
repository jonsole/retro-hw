"""The filter: does the envelope sweep the bass's brightness, and is it stable at the extremes?"""
import math
from fm_synth_model import FmSynth, FS
import demo

def bass():
    s = FmSynth(nv=8)
    demo.patches(s)
    lo, hi = demo.freq_words(demo.mid(45))
    s.write(1, lo); s.write(2, hi)
    return s

def brightness(x):                      # share of energy in the first difference: high-frequency content
    d = sum((a - b) ** 2 for a, b in zip(x[1:], x))
    e = sum(a * a for a in x) or 1
    return d / e

s = bass(); s.gate = 1
l, _ = s.render(FS // 2)
w = FS // 20
print("bass note, high-frequency share by 50 ms slice:",
      " ".join("%.3f" % brightness(l[i:i + w]) for i in range(0, 10 * w, w)))

for cut, res, name in ((2047, 15, "cutoff max, resonance max"), (0, 15, "cutoff min, resonance max"), (2047, 0, "cutoff max, no resonance")):
    s = bass(); s.write(0x101, cut); s.write(0x102, res); s.write(0x103, 0xFF0F)   # no envelope move
    s.gate = 1
    l, _ = s.render(FS)
    print("%-28s peak %5d  tail peak %5d" % (name, max(map(abs, l)), max(map(abs, l[-FS // 4:]))))
