"""The electric guitar on the simpler model (fm2_model.py): build/guitar2.wav, the tune of guitar.py.

  strings 0-2 (the power chord): wavetable strings -> each its own tone filter -> the amp
  the amp: distortion on the three strings together -> two biquads as the speaker cabinet
  lead (3): its own distortion and its own filter as its cabinet, mixed in clean
  bass, kick, snare, hat: clean; the hat through its own high-pass
"""
import math
import os
import sys
import time
import wave
from array import array

from fm2_model import FmSynth2, FS
from demo import SINE, SAW, NOISE, env, freq_words
from filter_demo import vox, gen, filt, cut_for, setf
import biquad as B
import guitar as G

WT = 5
BLOCK = 240


def amp_voice(s, v, vl, vr):
    s.write(v << 5, s.ram[v << 5] | 1 << 9)
    s.write(v << 5 | 3, vl | vr << 8)


def string(s, v, bright):
    gen(s, v, 1, WT, 1, 136, env(15, 6, 3, 9), pw=bright << 12)       # the pluck, all the pickup's harmonics
    gen(s, v, 2, WT, 1, 104, env(15, 3, 8, 8), pw=2 << 12, det=2)     # the body, the lowest six


def patches(s):
    G.tables(s)
    for v in (0, 1, 2):
        vox(s, v, filt=1)
        amp_voice(s, v, 64, 64)
        string(s, v, 0)
        filt(s, v, cut_for(1800), 4, lp=15, bp=8)                     # the guitar's tone going into the amp
    s.write(0x110, 3 | 14 << 4)                                       # the amp: asymmetric clip, gain 25
    B.load(s, 0, B.lowpass(4000, 0.8))                                # the cabinet: two low-passes in a row,
    B.load(s, 1, B.lowpass(4000, 0.8))                                # 24 dB an octave above 4 kHz
    s.write(0x112, 12)                                                # the amp's level in the mix
    vox(s, 3, filt=1, vl=40, vr=56)                                   # lead
    string(s, 3, 1)
    s.write(3 << 5 | 20, 0 << 2 | 11 << 4)                            # its own soft drive
    filt(s, 3, cut_for(3800), 5)
    vox(s, 4, vl=40, vr=40)                                           # bass
    gen(s, 4, 1, SAW, 1, 60, env(15, 6, 6, 9))
    gen(s, 4, 2, SINE, 1, 120, env(15, 4, 10, 9))
    s.write(4 << 5 | 20, 4 << 4)
    vox(s, 5, vl=56, vr=56)                                           # kick
    gen(s, 5, 1, SINE, 1, 255, env(15, 9, 0, 9))
    vox(s, 7, vl=34, vr=34)                                           # snare
    gen(s, 7, 1, NOISE, 1, 150, env(15, 10, 0, 10))
    vox(s, 6, filt=1, vl=18, vr=28)                                   # hat, through its own high-pass
    gen(s, 6, 1, NOISE, 1, 160, env(15, 12, 0, 12))
    filt(s, 6, cut_for(6000), 2, lp=0, hp=15)
    s.write(0x100, 40)                                                # master volume, a gain of 1.25


def main():
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 16.0
    spb = FS * 60.0 / 120.0
    s = FmSynth2(nv=8, os_=2)
    patches(s)
    ev = []
    for t, v, hz, ln, kind in G.score():
        ev.append((round(t * spb), 1, v, hz, kind))
        ev.append((round((t + ln) * spb), 0, v, hz, kind))
    ev.sort(key=lambda e: (e[0], e[1]))
    total = int(secs * FS)
    pcm, sweep = array('h'), {}
    pos, i, t0 = 0, 0, time.time()
    while pos < total:
        while i < len(ev) and ev[i][0] <= pos:
            _, on, v, hz, kind = ev[i]
            i += 1
            if on:
                setf(s, v, hz)
                s.gate |= 1 << v
                if kind in ('kick', 'lead'):
                    sweep[v] = (kind, pos, hz)
            else:
                s.gate &= ~(1 << v)
        for v, (kind, start, hz) in sweep.items():
            t = (pos - start) / FS
            if kind == 'kick':
                setf(s, v, 50.0 + 100.0 * math.exp(-t / 0.02))
            elif t > 0.18:
                setf(s, v, hz * (1 + 0.006 * min(1.0, (t - 0.18) / 0.2) * math.sin(2 * math.pi * 5.5 * t)))
        l, r = s.render(min(BLOCK, total - pos))
        for a, b in zip(l, r):
            pcm.append(a)
            pcm.append(b)
        pos += len(l)
    os.makedirs('../build', exist_ok=True)
    path = '../build/guitar2.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, peak %d of 32767, %d samples clipped, %.0f s to render"
          % (os.path.abspath(path), total / FS, s.peak, s.clipped, time.time() - t0))


if __name__ == '__main__':
    main()
