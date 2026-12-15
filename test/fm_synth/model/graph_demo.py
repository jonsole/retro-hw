"""What "any input can name any node" adds: build/graph_demo.wav. On the bank model, through the driver.

   1  a lead note, plain
   2  the same with vibrato: a slow sine generator into the pitch of both its generators, the
      slow generator's own envelope bringing it in late
   3  a chord with tremolo: a slow sine into the level of every sawtooth
   4  random pitch: slow noise (a new value ten times a second) into a generator's pitch
   5  random loudness: slow noise into a generator's level
   6  a bass riff, its filter moved by a generator kept for that (as before: 4 generators a note)
   7  the same, the filter moved by the envelope itself (3 generators a note)
   8  a sine bent by itself (FB), for comparison
   9  a sine bent by its own channel's output, after the filter: the filter opens through the note
  10  a chord chopped: an envelope whose key is a slow pulse generator; the pulse doubles in speed
  11  one generator times another (a ring modulator): a tune against a fixed 317 Hz
  12  all three inputs of one generator: the lead bent by its partner, with vibrato and tremolo

    python graph_demo.py [first last]
"""
import math
import os
import sys
import wave
from array import array

import song
from song import chan, g, cut_for
from fm3_model import FmSynth3, FS, A_OUT, PITCH, LEVEL, TIMES, BEND
from driver import Driver, LFO_NOTE
from demo import SINE, SAW, PULSE, NOISE, env, mid

BLOCK = 240
GAP = 0.4

LEAD = dict(envs=[env(12, 6, 8, 8), env(13, 5, 12, 8)],
            gens=[g(SINE, 70, 0, mult=2), g(SINE, 200, 1, 1, bent_by=(0,))])
LEADV = dict(envs=[env(12, 6, 8, 8), env(13, 5, 12, 8), env(4, 0, 15, 10)],
             gens=[g(SINE, 70, 0, mult=2, ins=[(2, PITCH, 1)]), g(SINE, 200, 1, 1, bent_by=(0,), ins=[(2, PITCH, 1)]),
                   g(SINE, 64, 2, lfo=1, restart=0)])
LEAD3 = dict(envs=[env(12, 6, 8, 8), env(13, 5, 12, 8), env(4, 0, 15, 10)],
             gens=[g(SINE, 70, 0, mult=2, ins=[(2, PITCH, 1)]),
                   g(SINE, 200, 1, 1, bent_by=(0,), ins=[(2, PITCH, 1), (3, LEVEL, 16)]),
                   g(SINE, 64, 2, lfo=1, restart=0), g(SINE, 255, 2, mult=0, lfo=1, restart=0)])
TREM = dict(envs=[env(9, 0, 15, 8), env(15, 0, 15, 10)],
            gens=[g(SAW, 60, 0, 2, det=d, restart=0, ins=[(4, LEVEL, 22)]) for d in (-8, -3, 3, 8)]
            + [g(SINE, 255, 1, lfo=1, restart=0)])
BLEEP = dict(envs=[env(15, 0, 15, 10)],
             gens=[g(SINE, 200, 0, 1, ins=[(1, PITCH, 16)]), g(NOISE, 255, 0, lfo=1, restart=0)])
SPUTTER = dict(envs=[env(15, 0, 15, 10)],
               gens=[g(SAW, 110, 0, 2, ins=[(2, LEVEL, 30)]), g(SAW, 110, 0, 2, det=5, ins=[(2, LEVEL, 30)]),
                     g(NOISE, 255, 0, lfo=1, restart=0)])
BASS_GEN = dict(envs=[song.PLUCKED, env(15, 7, 1, 8)], moves=(3,), mover=3,
                gens=[g(SAW, 90, 0, 3), g(SAW, 90, 0, 3, det=6), g(PULSE, 60, 0, 3, pw=1024), g(song.STEADY, 255, 1)])
BASS_ENV = dict(envs=[song.PLUCKED, env(15, 7, 1, 8)], moves=(3,), mover=('e', 1),
                gens=[g(SAW, 90, 0, 3), g(SAW, 90, 0, 3, det=6), g(PULSE, 60, 0, 3, pw=1024)])
SELF_FB = dict(envs=[env(15, 0, 15, 9)], gens=[g(SINE, 220, 0, 1, fb=4)])
FILT_FB = dict(envs=[env(15, 0, 15, 9), env(3, 0, 15, 9)], moves=(5,), mover=('e', 1),
               gens=[g(SINE, 220, 0, 5, ins=[(('c', 5), BEND, 12)])])
CHOP = dict(envs=[env(15, 0, 15, 12), env(14, 8, 5, 11)], egate={1: 2},
            gens=[g(SAW, 70, 1, 2, det=-5, restart=0), g(SAW, 70, 1, 2, det=5, restart=0), g(PULSE, 255, 0, lfo=1)])
RING = dict(envs=[env(15, 6, 9, 8), env(15, 0, 15, 12)],
            gens=[g(SAW, 220, 0, 1, ins=[(1, TIMES, 32)]), g(SINE, 255, 1, lfo=1, restart=0)])


def notes(inst, ns, every, ln, key=None, at=0.0):
    return [(at + k * every, lambda d, s, t, n=n, k=k: d.on(t, inst, mid(n), ln, key=key and (key if key != '*' else 'k%d' % k)))
            for k, n in enumerate(ns)]


def chord(inst, ns, ln):
    return [(0.0, lambda d, s, t, n=n, k=k: d.on(t, inst, mid(n), ln, key='k%d' % k)) for k, n in enumerate(ns)]


def lfo(hz, at=0.0):
    return [(at, lambda d, s, t: d.freq(LFO_NOTE, hz))]


def plain(s):
    chan(s, 1, vl=50, vr=50)
    chan(s, 2, vl=56, vr=56, filt=1, cut=cut_for(2600), res=2)
    song.bass_sweep(s)
    chan(s, 5, vl=56, vr=56, filt=1, cut=cut_for(150), res=3, famt=44)


RIFF = (33, 33, 45, 33, 40, 33, 45, 40)
TAKES = [  # (what, seconds, the notes)
    ("lead, plain", 2.6, notes(LEAD, (76,), 1, 2.0, 'a')),
    ("lead, vibrato from a generator", 3.2, lfo(5.5) + notes(LEADV, (76,), 1, 2.6, 'a')),
    ("chord, tremolo from a generator", 3.6, lfo(4.5) + chord(TREM, (57, 60, 64), 3.0)),
    ("random pitch", 3.6, lfo(0.625) + notes(BLEEP, (72,), 1, 3.0, 'a')),
    ("random loudness", 3.6, lfo(1.25) + notes(SPUTTER, (45,), 1, 3.0, 'a')),
    ("bass, filter by a generator", 2.6, notes(BASS_GEN, RIFF, 0.25, 0.2, 'a')),
    ("bass, filter by the envelope", 2.6, notes(BASS_ENV, RIFF, 0.25, 0.2, 'a')),
    ("a sine bent by itself", 3.0, notes(SELF_FB, (45,), 1, 2.4, 'a')),
    ("bent by its filtered self", 4.2, notes(FILT_FB, (45,), 1, 3.6, 'a')),
    ("chord chopped by a generator", 4.4, lfo(4.0) + lfo(8.0, 2.0) + chord(CHOP, (57, 60, 64), 3.8)),
    ("one generator times another", 3.6, lfo(317.0) + notes(RING, (57, 60, 64, 69, 67, 64), 0.5, 0.45, 'a')),
    ("three inputs: bend, vibrato, tremolo", 3.6, lfo(5.5) + notes(LEAD3, (76,), 1, 3.0, 'a')),
]


def pitch(x):
    """Hz, from the upward crossings of 0."""
    c = [k + a / (a - b) for k, (a, b) in enumerate(zip(x, x[1:])) if a < 0 <= b]
    return (len(c) - 1) * FS / (c[-1] - c[0]) if len(c) > 1 else 0


def main():
    a = [int(v) for v in sys.argv[1:3]]
    takes = TAKES[a[0] - 1:a[1]] if len(a) == 2 else TAKES
    s = FmSynth3(os_=2)
    s.fast = True
    d = Driver(s)
    s.write(A_OUT, 32)
    plain(s)
    ls, rs, t0 = [], [], 0.0
    for name, secs, evs in takes:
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
                d.drop()
            l, r = s.render(BLOCK)
            ls += l
            rs += r
        x = ls[at:]
        q = [x[k:k + 6000] for k in range(0, len(x) - 5999, 6000)]
        print("%5.1f s  %s" % (t0, name))
        print("         loudness each 1/8 s: %s" % ' '.join(str(int(math.sqrt(sum(v * v for v in c) / len(c)))) for c in q))
        print("         pitch each 1/8 s:    %s" % ' '.join('%.0f' % pitch(c) for c in q))
        t0 += secs
    peak = max(max(map(abs, ls)), max(map(abs, rs)), 1)
    pcm = array('h')
    for x, y in zip(ls, rs):
        pcm.append(int(x * 30000.0 / peak))
        pcm.append(int(y * 30000.0 / peak))
    os.makedirs('../build', exist_ok=True)
    path = '../build/graph_demo.wav' if len(a) != 2 else '../build/graph_part.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, peak %d, %d samples clipped, %d notes dropped" % (path, len(ls) / FS, peak, s.clipped, d.dropped))


if __name__ == '__main__':
    main()
