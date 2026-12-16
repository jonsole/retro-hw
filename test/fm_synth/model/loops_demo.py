"""Two kinds of loop the banks allow: build/loops_demo.wav.

Generators bending each other in a ring:
  1 two sines, each bending the other, more and more: pure, then rich, then wild
  2 the same pair an octave apart at a moderate depth, as a bass
  3 three in a ring at 1 : 3 : 7, struck
A channel feeding an earlier one (channel 1's output also goes into channel 2, a band-pass, which
goes back into channel 1):
  4 the amount turned up over four seconds: a second resonance grows, then the loop sings by itself
  5 the same loop with distortion in channel 1 holding it
"""
import os
import time
import wave
from array import array

from fm3_model import FmSynth3, FS, A_CH
from demo import SINE, SAW, PULSE, env, mid
from bank_demo import note, envl, genr, chan

BLOCK = 240
RIFF = [(0.25 * k, 0, mid(n), 0.21) for k, n in enumerate((33, 33, 45, 33, 36, 36, 48, 36))]


def ring_rising():
    s = FmSynth3(ng=2, nc=1, os_=1)
    chan(s, 1)
    envl(s, 0, env(3, 0, 15, 8), 0)                               # a slow attack: the depth rises for 2.5 s
    genr(s, 0, SINE, 1, 255, 0, 0, dest=1, bent_by=(1,))
    genr(s, 1, SINE, 1, 255, 0, 0, dest=1, bent_by=(0,))
    return s, [(0.0, 0, mid(45), 4.0)], 4.4, None


def ring_bass():
    s = FmSynth3(ng=2, nc=1, os_=1)
    chan(s, 1)
    envl(s, 0, env(15, 5, 6, 9), 0)
    genr(s, 0, SINE, 1, 110, 0, 0, dest=1, bent_by=(1,))
    genr(s, 1, SINE, 2, 110, 0, 0, bent_by=(0,))
    return s, RIFF, 2.3, None


def ring_three():
    s = FmSynth3(ng=3, nc=1, os_=1)
    chan(s, 1)
    envl(s, 0, env(15, 4, 0, 4), 0)
    genr(s, 0, SINE, 1, 150, 0, 0, dest=1, bent_by=(2,))
    genr(s, 1, SINE, 3, 130, 0, 0, bent_by=(0,))
    genr(s, 2, SINE, 7, 110, 0, 0, bent_by=(1,))
    return s, [(0.0, 0, mid(57), 0.3), (1.1, 0, mid(50), 0.3)], 2.8, None


def channel_loop(drive, amount):
    def build():
        s = FmSynth3(ng=3, nc=2, os_=2 if drive else 1)
        envl(s, 0, env(13, 0, 15, 9), 0)
        genr(s, 0, SAW, 1, 60, 0, 0, dest=1)
        genr(s, 1, SAW, 1, 60, 0, 0, dest=1, det=6)
        genr(s, 2, PULSE, 1, 40, 0, 0, dest=1, pw=1024)
        chan(s, 1, filt=1, cut=1250, res=3)                       # the sound's own low-pass, heard
        chan(s, 2, filt=1, nxt=1, cut=1050, res=8, lp=0, bp=15)   # a band-pass near 700 Hz, back into channel 1
        if drive:
            s.write(A_CH, s.ram[A_CH] | 0 << 2 | drive << 4)      # soft clip in channel 1

        def cb(s, t):                                             # channel 1's SEND to channel 2
            a = amount if drive else min(amount, int(t * amount / 4.0))
            s.write(A_CH + 6, 2 | (a & 0xFF) << 8)
        ev = RIFF + [(2.0 + t, n, hz, ln) for t, n, hz, ln in RIFF] if not drive else RIFF
        return s, ev, 4.6 if not drive else 2.6, cb
    return build


PARTS = [("two in a ring, rising", ring_rising), ("ring bass", ring_bass), ("three in a ring", ring_three),
         ("channel loop, rising", channel_loop(0, 70)), ("channel loop, distorted", channel_loop(4, 50))]


def render(s, events, secs, cb):
    ev = []
    for t, n, hz, ln in events:
        ev.append((round(t * FS), 1, n, hz))
        ev.append((round((t + ln) * FS), 0, n, hz))
    ev.sort(key=lambda e: (e[0], e[1]))
    total, pos, i = int(secs * FS), 0, 0
    ls, rs = [], []
    while pos < total:
        while i < len(ev) and ev[i][0] <= pos:
            _, on, n, hz = ev[i]
            i += 1
            if on:
                note(s, n, hz)
                s.gate |= 1 << n
            else:
                s.gate &= ~(1 << n)
        if cb:
            cb(s, pos / FS)
        l, r = s.render(min(BLOCK, total - pos))
        ls += l
        rs += r
        pos += len(l)
    return ls, rs


def main():
    pcm, t0 = array('h'), time.time()
    for name, fn in PARTS:
        s, ev, secs, cb = fn()
        ls, rs = render(s, ev, secs, cb)
        peak = max(max(map(abs, ls)), max(map(abs, rs)), 1)
        print("%5.1f s  %-24s (peak before levelling %5d)" % (len(pcm) / 2 / FS, name, peak))
        for a, b in zip(ls, rs):
            pcm.append(int(a * 24000.0 / peak))
            pcm.append(int(b * 24000.0 / peak))
        pcm.extend([0] * (2 * int(0.4 * FS)))
    os.makedirs('../build', exist_ok=True)
    path = '../build/loops_demo.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, %.0f s to render" % (os.path.abspath(path), len(pcm) / 2 / FS, time.time() - t0))


if __name__ == '__main__':
    main()
