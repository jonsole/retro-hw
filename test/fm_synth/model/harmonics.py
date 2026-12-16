"""Controlling the harmonics: the same notes with six wavetables, to build/harmonics.wav.

Each timbre plays C3, G3, C4, E4 one after another and then together, 2.4 s a timbre, with no
distortion and no filter, so what is heard is the table alone:
  1 the fundamental only            4 organ drawbars (1, 2, 3, 4, 6, 8)
  2 odd harmonics (hollow)          5 a vowel, "ah" (two resonances)
  3 every harmonic to 16 (bright)   6 a guitar string at the bridge pickup
"""
import math
import os
import time
import wave
from array import array

from fm_synth_model import FmSynth, FS
from demo import env, freq_words, mid, op, voice, idle
import wavetable as W


def vowel(f0, formants, n):
    return [sum(math.exp(-((k * f0 - fc) / bw) ** 2) for fc, bw in formants) / k ** 0.5 for k in range(1, n + 1)]


TIMBRES = [
    [1],
    [1 / k if k % 2 else 0 for k in range(1, 16)],
    [1 / k for k in range(1, 17)],
    [1, 0.8, 0.6, 0.5, 0, 0.3, 0, 0.2],
    vowel(130.8, ((700, 130), (1150, 150), (2600, 300)), 24),
    W.guitar(24),
]
NOTES = (48, 55, 60, 64)


def main():
    s = FmSynth(nv=4)
    for t, amps in enumerate(TIMBRES):
        W.load(s, t, W.from_harmonics(amps))
    for v in range(4):
        idle(s, v)
        voice(s, v, 7, vl=44 if v % 2 else 30, vr=30 if v % 2 else 44)
        lo, hi = freq_words(mid(NOTES[v]))
        s.write(v << 5 | 1, lo)
        s.write(v << 5 | 2, hi)
    seg, step = int(2.4 * FS), int(0.3 * FS)
    pcm = array('h')
    t0 = time.time()
    for t in range(len(TIMBRES)):
        for v in range(4):
            op(s, v, 0, 5, 1, 200, env(14, 4, 11, 9), pw=t << 12)
        for n in range(seg):
            if n % step == 0:
                k = n // step
                s.gate = (1 << k) if k < 4 else 15 if k < 7 else 0     # four notes, the chord, a rest
            l, r = s.sample()
            pcm.append(l)
            pcm.append(r)
    os.makedirs('../build', exist_ok=True)
    path = '../build/harmonics.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, peak %d of 32767, %d samples clipped, %.0f s to render"
          % (os.path.abspath(path), len(pcm) / 2 / FS, s.peak, s.clipped, time.time() - t0))


if __name__ == '__main__':
    main()
