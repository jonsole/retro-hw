"""An electric guitar from the synth as it is: build/guitar.wav, 16 s.

    python guitar.py [wt] [seconds]        wt: the strings from wavetables, to build/guitar_wt.wav

The amplifier is the two filters in series with the distortion between them:
  voices 0-2 (a power chord) -> filter A (the tone before the amp) -> distortion -> filter B (the cabinet)
The three strings are summed BEFORE the distortion, which is what makes a power chord sound as it
does. The lead (voice 3) has its own distortion and joins at the cabinet, so it does not mix with
the chord in the amp. Software does what the core leaves to it: the lead's vibrato and the kick's
falling pitch are FREQ writes every 5 ms, as a machine's interrupt would make them.

A string is four partials (ALG 7): a saw and a narrow pulse for the bright pluck, which die fast,
and two sines (the note and its octave) that ring on.
"""
import math
import os
import sys
import time
import wave
from array import array

from fm_synth_model import FmSynth, FS
from demo import SINE, SAW, PULSE, NOISE, env, freq_words, mid, op, voice, idle
import wavetable as W

BLOCK = 240                    # 5 ms


def cut_for(hz):
    return round(2047 * math.log(hz / 30.0) / math.log(400.0))


def string(s, v, route, scale=1, shape=0, drv=0, vl=0, vr=0):
    voice(s, v, 7, route=route, vl=vl, vr=vr, shape=shape, drv=drv)
    op(s, v, 0, SAW, 1, 20 * scale, env(15, 7, 3, 9))            # the pluck: bright, dies quickly
    op(s, v, 1, PULSE, 1, 10 * scale, env(15, 8, 2, 9), pw=1024, det=3)
    op(s, v, 2, SINE, 2, 12 * scale, env(15, 5, 5, 8))           # the octave
    op(s, v, 3, SINE, 1, 20 * scale, env(15, 3, 8, 8))           # the note itself rings longest


def string_wt(s, v, route, bright, scale=1, shape=0, drv=0):
    """A string from wavetables: the pickup's full set of harmonics for the pluck, which dies
    quickly, over a table of the lowest six, which rings on. Tables are loaded by tables()."""
    voice(s, v, 7, route=route, shape=shape, drv=drv)
    op(s, v, 0, 5, 1, 34 * scale, env(15, 6, 3, 9), pw=bright << 12)
    op(s, v, 1, 5, 1, 26 * scale, env(15, 3, 8, 8), pw=2 << 12, det=2)
    op(s, v, 2, SINE, 1, 0, env(15, 0, 15, 15))
    op(s, v, 3, SINE, 1, 0, env(15, 3, 8, 8))


def tables(s):
    W.load(s, 0, W.from_harmonics(W.guitar(32)))        # bridge pickup, for the low strings
    W.load(s, 1, W.from_harmonics(W.guitar(16)))        # the same with 16 harmonics, for the lead's high notes
    W.load(s, 2, W.from_harmonics(W.guitar(6)))         # the body of the note


def patches(s, wt=False):
    for v in range(8):
        idle(s, v)
    if wt:
        tables(s)
        for v in (0, 1, 2):
            string_wt(s, v, route=1, bright=0)
        string_wt(s, 3, route=2, bright=1, scale=2, shape=0, drv=11)
    else:
        for v in (0, 1, 2):
            string(s, v, route=1)
        string(s, 3, route=2, scale=2, shape=0, drv=11)          # lead: its own soft drive, into the cabinet
    # filter A: the guitar's tone going into the amp, low-pass with some band-pass (a mid push)
    s.write(0x100, 15 | 8 << 4)
    s.write(0x101, cut_for(1800))
    s.write(0x102, 4)
    s.write(0x103, 0xFF0F)
    # filter B: the cabinet, a low-pass near 3.8 kHz with a little resonance; before it, the amp
    s.write(0x108, 8)
    s.write(0x109, cut_for(3800))
    s.write(0x10A, 6)
    s.write(0x10B, 0xFF0F)
    s.write(0x10D, 56 | 56 << 8)
    s.write(0x10E, 1 | 3 << 1 | 13 << 4)                         # SERIES, asymmetric clip, gain 20
    # the output: a soft drive of 2.5 as make-up gain (the amp's path alone is an eighth of full scale)
    s.write(0x110, 0 | 4 << 4)
    # bass
    voice(s, 4, 7, vl=40, vr=40, shape=0, drv=4)
    op(s, 4, 0, SAW, 1, 60, env(15, 6, 6, 9))
    op(s, 4, 1, SINE, 1, 120, env(15, 4, 10, 9))
    # kick, snare, hat
    voice(s, 5, 7, vl=56, vr=56)
    op(s, 5, 0, SINE, 1, 255, env(15, 9, 0, 9))
    voice(s, 7, 7, vl=34, vr=34)
    op(s, 7, 0, NOISE, 1, 150, env(15, 10, 0, 10))
    voice(s, 6, 7, vl=14, vr=22)
    op(s, 6, 0, NOISE, 1, 110, env(15, 12, 0, 12))


def score():
    """(beat, voice, hz, beats long, kind)"""
    ev = []
    roots = [40, 40, 43, 45, 40, 40, 38, 45]
    for bar, root in enumerate(roots):
        t0 = bar * 4
        for k in range(7):
            ln = 0.9 if k == 6 else 0.38
            for i, n in enumerate((root, root + 7, root + 12)):
                ev.append((t0 + k * 0.5, i, mid(n), ln, 'note'))
        for k in range(8):
            ev.append((t0 + k * 0.5, 4, mid(root - 12), 0.4, 'note'))
            ev.append((t0 + k * 0.5, 6, 3000.0, 0.1, 'note'))
        for b in (0, 2, 2.5):
            ev.append((t0 + b, 5, 150.0, 0.3, 'kick'))
        for b in (1, 3):
            ev.append((t0 + b, 7, 1500.0, 0.3, 'note'))
    lead = [(16, 76, 1.5), (17.5, 74, 0.5), (18, 71, 1), (19, 69, 1), (20, 71, 0.5), (20.5, 74, 0.5), (21, 76, 2.5),
            (24, 74, 1), (25, 69, 1), (26, 66, 1.5), (27.5, 69, 0.5), (28, 76, 0.5), (28.5, 79, 0.5), (29, 81, 2.8)]
    for t, n, ln in lead:
        ev.append((t, 3, mid(n), ln, 'lead'))
    return ev


def set_freq(s, v, hz):
    lo, hi = freq_words(hz)
    s.write(v << 5 | 1, lo)
    s.write(v << 5 | 2, hi)


def main():
    wt = 'wt' in sys.argv[1:]
    args = [a for a in sys.argv[1:] if a != 'wt']
    secs = float(args[0]) if args else 16.0
    spb = FS * 60.0 / 120.0
    s = FmSynth(nv=8, os_=2)
    patches(s, wt)
    ev = []
    for t, v, hz, ln, kind in score():
        ev.append((round(t * spb), 1, v, hz, kind))
        ev.append((round((t + ln) * spb), 0, v, hz, kind))
    ev.sort(key=lambda e: (e[0], e[1]))
    total = int(secs * FS)
    pcm = array('h')
    sweep = {}                      # voice -> (kind, start sample, base hz)
    pos, i, t0 = 0, 0, time.time()
    while pos < total:
        while i < len(ev) and ev[i][0] <= pos:
            _, on, v, hz, kind = ev[i]
            i += 1
            if on:
                set_freq(s, v, hz)
                s.gate |= 1 << v
                if kind in ('kick', 'lead'):
                    sweep[v] = (kind, pos, hz)
            else:
                s.gate &= ~(1 << v)
        for v, (kind, start, hz) in sweep.items():
            t = (pos - start) / FS
            if kind == 'kick':      # 150 Hz falling to 50 Hz in 60 ms
                set_freq(s, v, 50.0 + 100.0 * math.exp(-t / 0.02))
            elif t > 0.18:          # vibrato comes in after the note has sounded a while: 5.5 Hz, 0.6 %
                set_freq(s, v, hz * (1 + 0.006 * min(1.0, (t - 0.18) / 0.2) * math.sin(2 * math.pi * 5.5 * t)))
        l, r = s.render(min(BLOCK, total - pos))
        for a, b in zip(l, r):
            pcm.append(a)
            pcm.append(b)
        pos += len(l)
    os.makedirs('../build', exist_ok=True)
    path = '../build/guitar_wt.wav' if wt else '../build/guitar.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, peak %d of 32767, %d samples clipped, %.0f s to render"
          % (os.path.abspath(path), total / FS, s.peak, s.clipped, time.time() - t0))


if __name__ == '__main__':
    main()
