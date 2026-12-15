"""Audio feedback through a filter: the amp's output comes back into its input after a delay.
build/feedback_demo.wav, three parts on the simpler model (fm2_model.py):

  1 a plucked string: a click of noise goes round a loop as long as one cycle of the note, a
    low-pass in the loop taking a little off the top each time round (Karplus-Strong)
  2 an echo: the loop is a quarter of a second, and a low-pass in it makes each repeat duller
  3 a guitar's howl: a distorted chord with a short loop tuned by a peak in the loop; the
    feedback is turned up after the chord is struck and the note takes off
"""
import math
import os
import time
import wave
from array import array

from fm2_model import FmSynth2, FS
from demo import SINE, SAW, NOISE, env, mid
from filter_demo import vox, gen, filt, cut_for, setf, render
import biquad as B
import guitar2 as G2
import guitar as G

AMP = 1 << 9


def amp_on(s, v):
    s.write(v << 5, s.ram[v << 5] | AMP)


def string():
    s = FmSynth2(nv=1, os_=1)
    vox(s, 0)
    amp_on(s, 0)
    gen(s, 0, 1, NOISE, 15, 255, env(15, 14, 0, 14))              # the pluck: a few milliseconds of noise
    B.load(s, 0, B.lowpass(6000, 0.6))                            # in the loop: each trip loses some top
    s.write(0x111, 1 | 0)                                         # biquad 0 only (it is in the loop: the loop is the amp)
    s.write(0x113, 126)                                           # nearly all of it comes back
    notes = [(0.0, 40), (0.45, 47), (0.9, 52), (1.35, 55), (1.8, 59), (2.25, 64), (2.9, 52)]
    ev = [(t, 0, 500.0, 0.02) for t, n in notes]

    def cb(s, t):                                                 # software sets the loop's length for each note
        for t0, n in notes:
            if t0 <= t < t0 + 0.006:
                s.write(0x114, round(FS / mid(n)) - 2)
    return s, ev, 4.6, cb


def echo():
    s = FmSynth2(nv=1, os_=1)
    vox(s, 0, filt=1, fmod=1)
    amp_on(s, 0)
    gen(s, 0, 1, SAW, 1, 110, env(15, 6, 4, 9))
    gen(s, 0, 2, SAW, 1, 110, env(15, 6, 4, 9), det=5)
    gen(s, 0, 0, 6, 1, 255, env(15, 7, 2, 8))
    filt(s, 0, cut=900, res=5, famt=80)
    B.load(s, 1, B.lowpass(2200, 0.7))
    s.write(0x111, 2 | 4)                                         # biquad 1, in the loop: only the repeats are dulled
    s.write(0x113, 70)                                            # each repeat a little over half the one before
    s.write(0x114, 12000)                                         # a quarter of a second
    mel = [(0.0, 64), (0.5, 67), (1.0, 71), (1.5, 76)]
    return s, [(t, 0, mid(n), 0.18) for t, n in mel], 4.2, None


def howl():
    s = FmSynth2(nv=3, os_=2)
    G.tables(s)
    for v in (0, 1, 2):
        vox(s, v, filt=1)
        G2.amp_voice(s, v, 64, 64)
        G2.string(s, v, 0)
        filt(s, v, cut_for(1800), 4, lp=15, bp=8)
    s.write(0x110, 3 | 14 << 4)
    B.load(s, 0, B.lowpass(4000, 0.8))                            # the cabinet
    B.load(s, 1, B.peaking(660.0, 6.0, 18.0))                     # in the loop: what the room sends back
    s.write(0x111, 1 | 2 | 4)
    s.write(0x114, 291 - 29)                                      # with the distortion's own 29 samples: one cycle of 165 Hz
    s.write(0x112, 12)

    def cb(s, t):                                                 # the guitar is turned to face the amp after a second
        s.write(0x113, 0 if t < 1.0 else min(90, int((t - 1.0) * 90)))
    return s, [(0.0, v, mid(n), 1.6) for v, n in enumerate((40, 47, 52))], 5.0, cb


PARTS = [("plucked string", string), ("echo", echo), ("howl", howl)]


def main():
    pcm, t0 = array('h'), time.time()
    for name, fn in PARTS:
        s, ev, secs, cb = fn()
        ls, rs = render(s, ev, secs, cb)
        peak = max(max(map(abs, ls)), max(map(abs, rs)), 1)
        print("%5.1f s  %-15s (peak before levelling %5d)" % (len(pcm) / 2 / FS, name, peak))
        for a, b in zip(ls, rs):
            pcm.append(int(a * 24000.0 / peak))
            pcm.append(int(b * 24000.0 / peak))
        pcm.extend([0] * (2 * int(0.4 * FS)))
    path = '../build/feedback_demo.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, %.0f s to render" % (os.path.abspath(path), len(pcm) / 2 / FS, time.time() - t0))


if __name__ == '__main__':
    main()
