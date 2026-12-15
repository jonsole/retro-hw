"""Every setting of the amp's feedback loop, one at a time. build/fb_settings_demo.wav.
On the bank model, with the demo tune's instruments (song.py). FBAMT is of 32768.

  FBAMT   1- 3  one note and its echo: the amount 7680, 15360, 25600 (0.23, 0.47, 0.78)
  FBDLY   4- 6  the delay 3000, 6000, 16000 samples (1/16, 1/8, 1/3 s)
  BQ1FB   7- 9  an echo with no filter, a low-pass on the repeats, a high-pass on the repeats
  FBDLY  10-11  a delay of one cycle: plucked strings, FBDLY written for each note; the amp's
                other biquad as the string's damping, bright and dull
  FBAMT  12-14  one string, the amount 32512 (the most there was with 8 bits), 32700, 32760
         15-16  the string with the amount +32700 and -32700
         17-18  a guitar chord, the amount 384 (a howl in time) and 3072 (a howl at once)
  FBSRC  19-20  a generator scales the amount: a string damped when its key goes up, a howl
                swelled by an envelope

    python fb_settings_demo.py [first last]
"""
import math
import os
import sys
import wave
from array import array

import song
import biquad as B
from song import chan, amp, bq, g
from fm3_model import FmSynth3, FS, A_OUT
from driver import Driver
from demo import env, mid

BLOCK = 240
GAP = 0.45                              # the feedback off and the keys up, so the delay is silent for the next take
DAMP = dict(envs=[env(15, 0, 15, 11)], gens=[g(song.STEADY, 255, 0)], fb_mover=0)
SWELL = dict(envs=[env(3, 0, 15, 11)], gens=[g(song.STEADY, 255, 0)], fb_mover=0)


def note(at, n=76):
    return [(at, lambda d, s, t: d.on(t, song.LEAD, mid(n), 0.12, key='lead'))]


def pluck(at, n):
    def fn(d, s, t):
        s.write(A_OUT + 5, round(FS / mid(n)) - 2)
        d.on(t, song.PLUCK, 500.0, 0.025, key='pluck')
    return [(at, fn)]


def chord(at, hold):
    return [(at, lambda d, s, t: [d.on(t, song.STRING, mid(n), hold, key='string%d' % i) for i, n in enumerate((43, 50, 55))])]


def echo(fb, dly, filt=None):
    def fn(s):
        chan(s, 7, vl=50, vr=50, amp=1)
        if filt:
            bq(s, 1, filt)
        amp(s, mctrl=6 if filt else 0, vol=30, fb=fb, dly=dly)
    return fn


def string(fb, cut):
    def fn(s):
        chan(s, 7, vl=64, vr=64, amp=1)
        bq(s, 0, B.lowpass(cut, 0.6))
        amp(s, mctrl=1, vol=120, fb=fb, dly=200)
    return fn


def guitar(fb):
    def fn(s):
        song.HOWL[:] = [587.33, 9.0, 295, 0, 0]
        song.amp_guitar(s)
        s.write(A_OUT + 4, fb)
    return fn


SCALE = [e for k, n in enumerate((45, 52, 57, 60, 64)) for e in pluck(0.5 * k, n)]
TAKES = [  # (what, seconds, the amp, the notes)
    ("amount 7680", 3.0, echo(7680, 12000), note(0)),
    ("amount 15360", 3.5, echo(15360, 12000), note(0)),
    ("amount 25600", 5.5, echo(25600, 12000), note(0)),
    ("delay 3000", 2.5, echo(15360, 3000), note(0)),
    ("delay 6000", 3.0, echo(15360, 6000), note(0)),
    ("delay 16000", 4.5, echo(15360, 16000), note(0)),
    ("echo, no filter", 4.5, echo(23040, 9000), note(0)),
    ("low-pass on the repeats", 4.5, echo(23040, 9000, B.lowpass(1200, 0.7)), note(0)),
    ("high-pass on the repeats", 4.5, echo(23040, 9000, B.highpass(1500, 0.7)), note(0)),
    ("strings, bright", 4.5, string(32700, 9000), SCALE),
    ("strings, dull", 4.5, string(32700, 3000), SCALE),
    ("string, 32512", 2.5, string(32512, 9000), pluck(0, 57)),
    ("string, 32700", 4.5, string(32700, 9000), pluck(0, 57)),
    ("string, 32760", 6.5, string(32760, 9000), pluck(0, 57)),
    ("string, +32700", 3.5, string(32700, 9000), pluck(0, 57)),
    ("string, -32700", 3.5, string(-32700, 9000), pluck(0, 57)),
    ("chord, amount 384", 3.5, guitar(384), chord(0, 2.9)),
    ("chord, amount 3072", 3.5, guitar(3072), chord(0, 2.9)),
    ("string damped by its key", 5.5, string(32767, 9000),
     pluck(0, 57) + [(0, lambda d, s, t: d.on(t, DAMP, 100.0, 0.3, key='mover'))]
     + pluck(1.2, 57) + [(1.2, lambda d, s, t: d.on(t, DAMP, 100.0, 3.0, key='mover'))]),
    ("howl by an envelope", 4.5, guitar(640), chord(0, 3.4) + [(0, lambda d, s, t: d.on(t, SWELL, 100.0, 3.4, key='mover'))]),
]


def main():
    a = [int(v) for v in sys.argv[1:3]]
    takes = TAKES[a[0] - 1:a[1]] if len(a) == 2 else TAKES
    s = FmSynth3(os_=2)
    s.fast = True
    d = Driver(s)
    song.setup(s)
    ls, rs, t0 = [], [], 0.0
    for name, secs, cfg, evs in takes:
        cfg(s)
        evs = sorted(evs, key=lambda e: e[0])
        i, off, at = 0, False, len(ls)
        for b in range(int(secs * FS) // BLOCK):
            t = b * BLOCK / FS
            d.tick(t0 + t)
            while i < len(evs) and evs[i][0] <= t:
                evs[i][1](d, s, t0 + t)
                i += 1
            if not off and t >= secs - GAP:
                off = True
                s.write(A_OUT + 4, 0)
                d.drop()
            l, r = s.render(BLOCK)
            ls += l
            rs += r
        x = ls[at:]
        q = [int(math.sqrt(sum(v * v for v in x[k:k + 12000]) / 12000)) for k in range(0, len(x) - 11999, 12000)]
        print("%5.1f s  %-26s loudness each 1/4 s: %s" % (t0, name, ' '.join(map(str, q))))
        t0 += secs
    peak = max(max(map(abs, ls)), max(map(abs, rs)), 1)
    pcm = array('h')
    for x, y in zip(ls, rs):
        pcm.append(int(x * 30000.0 / peak))
        pcm.append(int(y * 30000.0 / peak))
    os.makedirs('../build', exist_ok=True)
    path = '../build/fb_settings_demo.wav' if len(a) != 2 else '../build/fb_settings_part.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, peak %d, %d samples clipped" % (path, len(ls) / FS, peak, s.clipped))


if __name__ == '__main__':
    main()
