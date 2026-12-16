"""The amp's feedback alone: one guitar chord (G, D, G) five times, the loop set differently each
time. build/howl_demo.wav. On the bank model, with the demo tune's guitar and amp (song.py).

  1  no feedback
  2  a little, held: the howl comes up on the chord's D as the chord dies away
  3  rising through the chord
  4  too much: the howl takes the amp over (a square wave alone)
  5  as 2, the loop tuned to the chord's G instead
  6  the feedback scaled by a generator (FBSRC): a slow envelope, so the howl swells by itself
  7  the same from a slow sine: the howl pulses

    python howl_demo.py [takes, as 367]
"""
import math
import os
import wave
from array import array

import song
from fm3_model import FmSynth3, FS, A_OUT
from driver import Driver, LFO_NOTE
from demo import SINE, env, mid

BLOCK = 240
LEN, HOLD = 4.5, 3.4                    # seconds a take, and of it the chord is held
SWELL_ATTACK = 3
D5, G5 = (587.33, 295), (783.99, 274)   # the peak in the loop, and the delay that makes the loop favour it
SWELL = dict(envs=[env(SWELL_ATTACK, 0, 15, 11)], gens=[song.g(song.STEADY, 255, 0)], fb_mover=0)
PULSE = dict(envs=[env(15, 0, 15, 11)], gens=[song.g(SINE, 255, 0, lfo=1, restart=0)], fb_mover=0)
ALL = [("no feedback", D5, lambda t: 0, None),
         ("a little, held", D5, lambda t: 6, None),
         ("rising", D5, lambda t: t * 6, None),
         ("too much", D5, lambda t: 80, None),
         ("a little, on G", G5, lambda t: 10, None),
         ("by an envelope", D5, lambda t: 20, SWELL),
         ("by a slow sine", D5, lambda t: 30, PULSE)]

import sys
TAKES = [ALL[int(c) - 1] for c in sys.argv[1]] if len(sys.argv) > 1 else ALL


def tone(x, f):
    c = 2 * math.cos(2 * math.pi * f / FS)
    s1 = s2 = 0.0
    for v in x:
        s1, s2 = v + c * s1 - s2, s1
    return math.sqrt(max(0.0, s1 * s1 + s2 * s2 - c * s1 * s2)) * 2 / len(x)


def main():
    s = FmSynth3(os_=2)
    s.fast = True
    d = Driver(s)
    song.setup(s)
    ls, rs = [], []
    d.freq(LFO_NOTE, 2.0)
    for k, (name, (hz, dly), fb, mover) in enumerate(TAKES):
        song.HOWL[:] = [hz, 9.0, dly, 0, 0]
        song.amp_guitar(s)
        t0 = k * LEN
        for i, n in enumerate((43, 50, 55)):
            d.on(t0, song.STRING, mid(n), HOLD, key='string%d' % i)
        if mover:
            d.on(t0, mover, 100.0, HOLD, key='mover')
        for b in range(int(LEN * FS) // BLOCK):
            t = t0 + b * BLOCK / FS
            d.tick(t)
            # the feedback off before the chord ends, so that the delay is silent for the next take
            s.write(A_OUT + 4, int(32 * fb(t - t0)) if t - t0 < HOLD else 0)       # the takes' amounts are of 1024
            l, r = s.render(BLOCK)
            ls += l
            rs += r
            if mover and b % 100 == 99 and t - t0 < HOLD:
                print("      %.1f s: the generator at %d of 32767" % (t - t0, s.y[d.mono['mover']['gs'][0]]))
        d.drop()
        print("%4.1f s  %-16s howl/chord at 0.5, 1.5, 2.5, 3 s:" % (t0, name), end='')
        for at in (0.5, 1.5, 2.5, 3.0):
            x = ls[int((t0 + at) * FS):int((t0 + at + 0.2) * FS)]
            howl = max(tone(x, f) for f in range(int(hz) - 30, int(hz) + 31, 5))
            chord = max(tone(x, f) for f in (98, 147, 196, 294, 392))
            print("  %4d/%4d" % (howl, chord), end='')
        print()
        if mover is PULSE:
            print("      the howl every 1/8 s:", end='')
            for q in range(4, 26):
                x = ls[int((t0 + q / 8) * FS):int((t0 + q / 8) * FS) + 4800]
                print(" %d" % max(tone(x, f) for f in range(520, 681, 10)), end='')
            print()
    peak = max(max(map(abs, ls)), max(map(abs, rs)), 1)
    pcm = array('h')
    for a, b in zip(ls, rs):
        pcm.append(int(a * 30000.0 / peak))
        pcm.append(int(b * 30000.0 / peak))
    os.makedirs('../build', exist_ok=True)
    with wave.open('../build/howl_demo.wav', 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote build/howl_demo.wav: %.1f s, peak %d, %d samples clipped" % (len(ls) / FS, peak, s.clipped))


if __name__ == '__main__':
    main()
