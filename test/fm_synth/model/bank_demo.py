"""What the banks allow that a fixed four-generator voice did not: build/bank_demo.wav.

  1 an electric piano with four generators a note, then with six (a third pair adds the bark
    of a hard-struck note)
  2 a filter sweep through one filter, then through two in a row (channel 1 into channel 2):
    a steeper, deeper "wow"
  3 a chord of three notes, each seven sawtooths a little apart sharing one envelope (21
    generators, 4 envelopes), spread left and right over two channels whose filters open together
"""
import os
import time
import wave
from array import array

from fm3_model import FmSynth3, FS, A_NOTE, A_ENV, A_GEN, A_CH, G, tap
from demo import SINE, SAW, PULSE, env, freq_words, mid

STEADY = 6
BLOCK = 240


def note(s, n, hz):
    lo, hi = freq_words(hz)
    s.write(A_NOTE + 2 * n, lo)
    s.write(A_NOTE + 2 * n + 1, hi)


def envl(s, e, adsr, n):
    s.write(A_ENV + 2 * e, adsr)
    s.write(A_ENV + 2 * e + 1, n)


def genr(s, i, wave_, mult, level, n, e, dest=0, bent_by=(), fb=0, det=0, pw=2048):
    """dest: channel 1 to 8, or 0 for not heard. bent_by: up to two generators, numbered from 0."""
    b = A_GEN + 8 * i
    src = [tap(G(k)) for k in bent_by] + [0, 0]
    s.write(b, wave_ | mult << 3 | fb << 10)
    s.write(b + 1, pw)
    s.write(b + 2, level | (det & 0xFF) << 8)
    s.write(b + 3, n | e << 4 | dest << 9)
    s.write(b + 4, src[0])
    s.write(b + 5, src[1])


def chan(s, c, vl=64, vr=64, filt=0, nxt=0, cut=0, res=0, famt=0, moved_by=None, lp=15, bp=0, hp=0):
    """c: channel 1 to 8. nxt: the channel it goes into, or 0 for the mix."""
    b = A_CH + 8 * (c - 1)
    s.write(b, filt | nxt << 8)
    s.write(b + 1, vl | vr << 8)
    s.write(b + 2, lp | bp << 4 | hp << 8)
    s.write(b + 3, cut)
    s.write(b + 4, res | (famt & 0xFF) << 8)
    s.write(b + 5, 0 if moved_by is None else moved_by + 1)


def piano(pairs):
    """pairs a note: each (bender's multiple, its level, its envelope, the heard one's level, envelope, detune)."""
    def build():
        n_g = 2 * len(pairs)
        s = FmSynth3(ng=4 * n_g, nc=1, os_=1)
        chan(s, 1, vl=58, vr=46)
        for n in range(4):
            for k, (mm, ml, me, cl, ce, det) in enumerate(pairs):
                i = n * n_g + 2 * k
                envl(s, i, me, n)
                envl(s, i + 1, ce, n)
                genr(s, i, SINE, mm, ml, n, i)
                genr(s, i + 1, SINE, 1, cl, n, i + 1, dest=1, bent_by=(i,), det=det)
        ev = [(0.2 * i, i, mid(n), 0.9) for i, n in enumerate((48, 55, 60, 64))]
        ev += [(1.3, i, mid(n), 1.2) for i, n in enumerate((45, 52, 57, 64))]
        return s, ev, 3.1
    return build


BODY = (1, 70, env(15, 8, 0, 9), 170, env(15, 5, 4, 8), 0)
TINE = (14, 40, env(15, 11, 0, 10), 120, env(15, 5, 4, 8), 5)
BARK = (1, 150, env(15, 10, 0, 10), 110, env(15, 6, 3, 8), -4)


def sweep(two):
    def build():
        s = FmSynth3(ng=4, nc=2, os_=1)
        envl(s, 0, env(15, 4, 12, 9), 0)
        envl(s, 1, env(15, 7, 1, 8), 0)
        genr(s, 0, SAW, 1, 90, 0, 0, dest=1)
        genr(s, 1, SAW, 1, 90, 0, 0, dest=1, det=6)
        genr(s, 2, PULSE, 1, 60, 0, 0, dest=1, pw=1024)
        genr(s, 3, STEADY, 1, 255, 0, 1)                          # the envelope that moves both filters
        chan(s, 1, filt=1, nxt=2 if two else 0, cut=450, res=9, famt=100, moved_by=3)
        chan(s, 2, filt=1, cut=450, res=2, famt=100, moved_by=3)
        return s, [(0.25 * k, 0, mid(n), 0.21) for k, n in enumerate((33, 33, 45, 33, 36, 36, 48, 36))], 2.3
    return build


def supersaw():
    s = FmSynth3(ng=22, nc=2, os_=1)
    for n in range(3):
        envl(s, n, env(9, 0, 15, 6), n)                           # one envelope a note, for its seven saws
        for k, det in enumerate((-9, -6, -3, 0, 3, 6, 9)):
            genr(s, 7 * n + k, SAW, 1, 36, n, n, dest=1 + k % 2, det=det)
    envl(s, 3, env(5, 0, 15, 6), 0)                               # a slow one, opening the filters
    genr(s, 21, STEADY, 1, 255, 0, 3)
    chan(s, 1, vl=64, vr=20, filt=1, cut=650, res=3, famt=90, moved_by=21)
    chan(s, 2, vl=20, vr=64, filt=1, cut=650, res=3, famt=90, moved_by=21)
    return s, [(0.0, n, mid(m), 3.2) for n, m in enumerate((50, 57, 62))] , 4.2


PARTS = [("piano, 4 generators a note", piano((BODY, TINE))), ("piano, 6 generators a note", piano((BODY, TINE, BARK))),
         ("sweep, one filter", sweep(False)), ("sweep, two filters in a row", sweep(True)),
         ("21 sawtooths, 4 envelopes", supersaw)]


def render(s, events, secs):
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
        l, r = s.render(min(BLOCK, total - pos))
        ls += l
        rs += r
        pos += len(l)
    return ls, rs


def main():
    pcm, t0 = array('h'), time.time()
    for name, fn in PARTS:
        s, ev, secs = fn()
        ls, rs = render(s, ev, secs)
        peak = max(max(map(abs, ls)), max(map(abs, rs)), 1)
        print("%5.1f s  %-28s (peak before levelling %5d)" % (len(pcm) / 2 / FS, name, peak))
        for a, b in zip(ls, rs):
            pcm.append(int(a * 24000.0 / peak))
            pcm.append(int(b * 24000.0 / peak))
        pcm.extend([0] * (2 * int(0.4 * FS)))
    os.makedirs('../build', exist_ok=True)
    path = '../build/bank_demo.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, %.0f s to render" % (os.path.abspath(path), len(pcm) / 2 / FS, time.time() - t0))


if __name__ == '__main__':
    main()
