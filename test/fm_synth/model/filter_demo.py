"""A filter on every voice, moved by one of the voice's tone generators: build/filter_demo.wav.

Six parts, the same sawtooth sound in each, on the simpler model (fm2_model.py):
  1 no filter                      4 wobble: a slow generator (4 Hz, then 8 Hz) moves it
  2 sweep: an envelope closes it   5 growl: a generator at the note's own pitch moves it
  3 slow open: an envelope opens   6 together: a swept bass, a pad opening and a hi-hat, each
    it over a chord                  voice with its own filter
"""
import math
import os
import time
import wave
from array import array

from fm2_model import FmSynth2, FS, STEADY
from demo import SINE, SAW, PULSE, NOISE, env, freq_words, mid

BLOCK = 240


def cut_for(hz):
    return round(2047 * math.log(hz / 30.0) / math.log(400.0))


def vox(s, v, alg=7, fb=0, filt=0, fmod=0, restart=0, vl=64, vr=64):
    s.write(v << 5, alg | fb << 3 | filt << 6 | restart << 7 | fmod << 8)
    s.write(v << 5 | 3, vl | vr << 8)


def gen(s, v, o, wave_, mult, level, e, det=0, pw=2048, fixed=0):
    b = v << 5
    s.write(b + 4 + 4 * o, wave_ | mult << 3 | fixed << 9)
    s.write(b + 5 + 4 * o, pw)
    s.write(b + 6 + 4 * o, level | (det & 0xFF) << 8)
    s.write(b + 7 + 4 * o, e)


def filt(s, v, cut, res, famt=0, lp=15, bp=0, hp=0):
    b = v << 5
    s.write(b + 21, lp | bp << 4 | hp << 8)
    s.write(b + 22, cut)
    s.write(b + 23, res | (famt & 0xFF) << 8)


def saws(s, v, e):
    """The sound: two saws a little apart and a narrow pulse, on generators 1 to 3."""
    gen(s, v, 1, SAW, 1, 90, e)
    gen(s, v, 2, SAW, 1, 90, e, det=6)
    gen(s, v, 3, PULSE, 1, 60, e, pw=1024)


def setf(s, v, hz):
    lo, hi = freq_words(hz)
    s.write(v << 5 | 1, lo)
    s.write(v << 5 | 2, hi)


RIFF = [(0.25 * k, 0, mid(n), 0.21) for k, n in enumerate((33, 33, 45, 33, 36, 36, 48, 36))]
PLUCK = env(15, 4, 12, 9)


def plain():
    s = FmSynth2(nv=1, os_=1)
    vox(s, 0)
    saws(s, 0, PLUCK)
    return s, RIFF, 2.3, None


def sweep():
    s = FmSynth2(nv=1, os_=1)
    vox(s, 0, filt=1, fmod=1)
    saws(s, 0, PLUCK)
    gen(s, 0, 0, STEADY, 1, 255, env(15, 7, 1, 8))               # an envelope and nothing else
    filt(s, 0, cut=450, res=9, famt=100)
    return s, RIFF, 2.3, None


def slow_open():
    s = FmSynth2(nv=3, os_=1)
    for v in range(3):
        vox(s, v, filt=1, fmod=1, vl=64 - 12 * v, vr=40 + 12 * v)
        saws(s, v, env(12, 0, 15, 7))
        gen(s, v, 0, STEADY, 1, 255, env(4, 0, 15, 6))            # a slow attack: the filter opens over a second
        filt(s, v, cut=500, res=4, famt=90)
    return s, [(0.0, v, mid(n), 3.0) for v, n in enumerate((45, 52, 57))], 3.9, None


def wobble():
    s = FmSynth2(nv=1, os_=1)
    vox(s, 0, filt=1, fmod=1)
    saws(s, 0, env(13, 0, 15, 9))
    gen(s, 0, 0, SINE, 1, 255, env(15, 0, 15, 10), fixed=1)       # a slow sine, not tied to the note
    filt(s, 0, cut=950, res=9, famt=45)
    s.write(24, 87)                                               # FREQ2: 4 Hz

    def cb(s, t):
        if t >= 1.75:
            s.write(24, 175)                                      # 8 Hz
    return s, [(0.0, 0, mid(33), 3.4)], 3.8, cb


def growl():
    s = FmSynth2(nv=1, os_=1)
    vox(s, 0, filt=1, fmod=1)
    saws(s, 0, PLUCK)
    gen(s, 0, 0, SINE, 1, 255, env(15, 5, 6, 9))                  # at the note's own pitch
    filt(s, 0, cut=900, res=8, famt=70)
    return s, RIFF, 2.3, None


def together():
    s = FmSynth2(nv=5, os_=1)
    vox(s, 0, filt=1, fmod=1, vl=60, vr=60)                       # bass, swept
    saws(s, 0, PLUCK)
    gen(s, 0, 0, STEADY, 1, 255, env(15, 7, 1, 8))
    filt(s, 0, cut=450, res=9, famt=100)
    for v in (1, 2, 3):                                           # pad, opening slowly
        vox(s, v, filt=1, fmod=1, vl=20 + 8 * v, vr=44 - 8 * v)
        saws(s, v, env(8, 0, 15, 7))
        gen(s, v, 0, STEADY, 1, 255, env(4, 0, 15, 6))
        filt(s, v, cut=600, res=3, famt=80)
    vox(s, 4, filt=1, vl=26, vr=40)                               # hi-hat: noise through its own high-pass
    gen(s, 4, 1, NOISE, 15, 220, env(15, 13, 0, 13))
    filt(s, 4, cut=cut_for(7000), res=2, lp=0, hp=15)
    ev = []
    for bar in range(2):
        t0 = bar * 2.0
        ev += [(t0 + t, v, hz, ln) for t, v, hz, ln in RIFF]
        ev += [(t0 + 0.25 * k, 4, 500.0, 0.05) for k in range(8)]
    ev += [(0.0, v, mid(n), 3.7) for v, n in zip((1, 2, 3), (57, 60, 64))]
    return s, ev, 4.6, None


PARTS = [("no filter", plain), ("sweep", sweep), ("slow open", slow_open), ("wobble", wobble), ("growl", growl),
         ("together", together)]


def render(s, events, secs, cb):
    ev = []
    for t, v, hz, ln in events:
        ev.append((round(t * FS), 1, v, hz))
        ev.append((round((t + ln) * FS), 0, v, hz))
    ev.sort(key=lambda e: (e[0], e[1]))
    total, pos, i = int(secs * FS), 0, 0
    ls, rs = [], []
    while pos < total:
        while i < len(ev) and ev[i][0] <= pos:
            _, on, v, hz = ev[i]
            i += 1
            if on:
                setf(s, v, hz)
                s.gate |= 1 << v
            else:
                s.gate &= ~(1 << v)
        if cb:
            cb(s, pos / FS)
        l, r = s.render(min(BLOCK, total - pos))
        ls += l
        rs += r
        pos += len(l)
    return ls, rs


def main():
    pcm, index, t0 = array('h'), [], time.time()
    for name, fn in PARTS:
        s, ev, secs, cb = fn()
        ls, rs = render(s, ev, secs, cb)
        peak = max(max(map(abs, ls)), max(map(abs, rs)), 1)
        index.append((name, len(pcm) / 2 / FS, peak))
        for a, b in zip(ls, rs):
            pcm.append(int(a * 24000.0 / peak))
            pcm.append(int(b * 24000.0 / peak))
        pcm.extend([0] * (2 * int(0.4 * FS)))
    os.makedirs('../build', exist_ok=True)
    path = '../build/filter_demo.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    for name, at, peak in index:
        print("%5.1f s  %-10s (peak before levelling %5d)" % (at, name, peak))
    print("wrote %s: %.1f s, %.0f s to render" % (os.path.abspath(path), len(pcm) / 2 / FS, time.time() - t0))


if __name__ == '__main__':
    main()
