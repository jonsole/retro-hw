"""Renders a short tune with five patches to build/demo.wav, for listening.

    python demo.py [seconds]          # default: the whole tune, 16 s

Voices: 0 bass (through the filter), 1 electric piano, 2 bell, 3-5 pad,
6 hi-hat. A patch is only words written to the settings, as software would.
"""
import os
import sys
import time
import wave
from array import array

from fm_synth_model import FmSynth, FS

SINE, SAW, TRI, PULSE, NOISE = 0, 1, 2, 3, 4


def env(ar, dr, sl, rr):
    return ar | dr << 4 | sl << 8 | rr << 12


def freq_words(hz):
    f = round(hz / FS * 2 ** 24)
    return f & 0xFFFF, f >> 16


def mid(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def op(s, v, o, wave_, mult, level, e, det=0, pw=2048, sync=0, ring=0):
    b = v << 5
    s.write(b + 4 + 4 * o, wave_ | mult << 3 | sync << 7 | ring << 8)
    s.write(b + 5 + 4 * o, pw)
    s.write(b + 6 + 4 * o, level | (det & 0xFF) << 8)
    s.write(b + 7 + 4 * o, e)


def voice(s, v, alg, fb=0, route=0, vl=64, vr=64, restart=0, shape=0, drv=0):
    b = v << 5
    s.write(b, alg | fb << 3 | restart << 7)
    s.write(b + 3, vl | vr << 8)
    s.write(b + 20, route | shape << 2 | drv << 4)


def idle(s, v):
    for o in range(4):
        op(s, v, o, SINE, 1, 0, env(15, 0, 15, 15))


def patches(s):
    for v in range(8):
        idle(s, v)
    # 0: SID-style bass: saw and pulse through the filter, cutoff swept by its envelope
    voice(s, 0, 7, route=1, vl=40, vr=40, shape=0, drv=7)
    op(s, 0, 0, SAW, 1, 130, env(14, 5, 12, 9))
    op(s, 0, 1, PULSE, 1, 70, env(14, 5, 12, 9), det=6, pw=1024)
    s.write(0x100, 15)                         # low-pass only
    s.write(0x101, 500)
    s.write(0x102, 9 | (90 << 8))              # resonance 9, envelope moves the cutoff up
    s.write(0x103, env(15, 6, 3, 8))
    s.write(0x104, 0x01)
    s.write(0x105, 64 | 64 << 8)
    # 1: electric piano, two pairs, a tine on one of them
    voice(s, 1, 4, vl=50, vr=30, shape=0, drv=2)
    op(s, 1, 0, SINE, 1, 70, env(15, 8, 0, 9))
    op(s, 1, 1, SINE, 1, 170, env(15, 5, 4, 8))
    op(s, 1, 2, SINE, 14, 40, env(15, 11, 0, 10))
    op(s, 1, 3, SINE, 1, 120, env(15, 5, 4, 8), det=5)
    # 2: bell
    voice(s, 2, 4, vl=30, vr=50)
    op(s, 2, 0, SINE, 7, 90, env(15, 4, 0, 6))
    op(s, 2, 1, SINE, 2, 130, env(15, 4, 0, 5))
    op(s, 2, 2, SINE, 5, 60, env(15, 4, 0, 6))
    op(s, 2, 3, SINE, 1, 100, env(15, 3, 0, 5))
    # 3-5: pad, three detuned saws and a triangle an octave down
    for v in (3, 4, 5):
        voice(s, v, 7, route=2, vl=22, vr=22)
        op(s, v, 0, SAW, 1, 40, env(5, 3, 14, 5))
        op(s, v, 1, SAW, 1, 40, env(5, 3, 14, 5), det=7)
        op(s, v, 2, SAW, 1, 40, env(5, 3, 14, 5), det=-7)
        op(s, v, 3, TRI, 0, 60, env(5, 3, 14, 5))
    # filter B: the pad, low-pass, opening slowly with each chord
    s.write(0x108, 15)
    s.write(0x109, 650)
    s.write(0x10A, 3 | (50 << 8))
    s.write(0x10B, env(4, 4, 10, 5))
    s.write(0x10C, 0x38)
    s.write(0x10D, 64 | 64 << 8)
    # the output: a little soft drive on the whole mix
    s.write(0x110, 0 | 2 << 4)
    # 6: hi-hat, noise
    voice(s, 6, 7, vl=22, vr=34)
    op(s, 6, 0, NOISE, 1, 90, env(15, 11, 0, 11))


def score():
    """(time in beats, voice, midi note, length in beats)"""
    ev = []
    chords = [(57, (57, 60, 64)), (53, (53, 57, 60)), (48, (48, 52, 55)), (55, (55, 59, 62))]
    for bar in range(8):
        root, tri = chords[bar % 4]
        t0 = bar * 4
        for i, n in enumerate(tri):
            ev.append((t0, 3 + i, n + 12, 3.9))
        for k in range(8):
            ev.append((t0 + k * 0.5, 0, root - 12 + (12 if k % 4 == 3 else 0), 0.4))
            ev.append((t0 + k * 0.5 + 0.25, 6, 60, 0.12))
        arp = [tri[0], tri[1], tri[2], tri[1] + 12, tri[2] + 12, tri[1] + 12, tri[2], tri[1]]
        if bar >= 2:
            for k, n in enumerate(arp):
                ev.append((t0 + k * 0.5, 1, n + 12, 0.45))
        if bar % 2 == 0:
            ev.append((t0, 2, tri[2] + 24, 3.0))
    return ev


def heavy(s):
    """The same tune pushed: up to 128 times the gain, a hard fuzz bass into a resonant filter,
    a wavefolded piano, an asymmetric pad, and a drive on the whole mix."""
    def vfx(v, route, shape, drv, hi=0):
        s.write(v << 5 | 20, route | shape << 2 | drv << 4 | hi << 8)
    vfx(0, 1, 1, 12, 1)                    # bass: hard clip, gain 128
    s.write(0x102, 12 | (90 << 8))         # filter A: more resonance
    vfx(1, 0, 2, 6)                        # piano: fold, gain 4
    vfx(2, 0, 0, 5)                        # bell: soft, gain 3
    for v in (3, 4, 5):
        vfx(v, 2, 3, 9, 1)                 # pad: asymmetric, gain 64, through filter B
    s.write(0x110, 0 | 9 << 4)             # the mix: soft, gain 8


def extras(s):
    """On top of `heavy`: the other three ideas.
    - the bass goes A -> a fuzz -> B (SERIES), so filter B sees a clipped, filtered bass;
      the pad is then taken off B and left raw so it stays out of that chain
    - the piano's drive follows its envelope: a hard note starts overdriven and cleans as it dies
    - the bell and the hat are bit-crushed, the whole mix a little as well
    """
    def vfx(v, route, shape, drv, hi=0):
        s.write(v << 5 | 20, route | shape << 2 | drv << 4 | hi << 8)
    s.write(0x108 + 6, 1 | 0 << 1 | 9 << 4)            # B: SERIES, soft clip, drive 9, between A and B
    s.write(0x108, 15)
    s.write(0x109, 1400)
    s.write(0x10A, 5)
    s.write(0x10B, 0xFF0F)                              # no envelope on B's cutoff
    s.write(0x10C, 0)
    vfx(0, 1, 0, 6)                                     # bass: a milder soft drive before A
    for v in (3, 4, 5):
        vfx(v, 0, 3, 5)                                 # pad: raw, asymmetric, gain 3
    vfx(1, 0, 0, 3)                                     # piano: soft, base gain 2 ...
    s.write(1 << 5 | 22, 100)                           # ... rising with its envelope (DAMT 100: up to +12 steps)
    s.write(2 << 5 | 21, 6 | 3 << 4)                    # bell: drop 6 bits, hold 3 samples more
    s.write(6 << 5 | 21, 7 | 1 << 4)                    # hat: drop 7 bits, hold 1
    s.write(0x111, 2 | 0 << 4)                          # the mix: drop 2 bits


def dry(s):
    """The same tune with no distortion and the pad past the filters: what it was before."""
    for v in range(8):
        b = v << 5
        s.write(b + 20, s.ram[b + 20] & 1 if s.ram[b + 20] & 3 == 1 else 0)
    s.write(0x110, 0)


def main():
    args = [a for a in sys.argv[1:] if a not in ('dry', 'heavy', 'extras') and not a.startswith('os=')]
    is_dry = 'dry' in sys.argv[1:]
    is_heavy = 'heavy' in sys.argv[1:] or 'extras' in sys.argv[1:]
    is_extras = 'extras' in sys.argv[1:]
    os_ = int(([a for a in sys.argv[1:] if a.startswith('os=')] or ['os=1'])[0][3:])
    secs = float(args[0]) if args else 16.0
    bpm = 120.0
    spb = FS * 60.0 / bpm
    s = FmSynth(nv=8, os_=os_)
    patches(s)
    if is_dry:
        dry(s)
    if is_heavy:
        heavy(s)
    if is_extras:
        extras(s)
    # one list of (sample, kind, voice, note)
    ev = []
    for t, v, n, ln in score():
        ev.append((round(t * spb), 1, v, n))
        ev.append((round((t + ln) * spb), 0, v, n))
    ev.sort()
    total = int(secs * FS)
    out_l, out_r = array('h'), array('h')
    pos, i, t0 = 0, 0, time.time()
    while pos < total:
        while i < len(ev) and ev[i][0] <= pos:
            _, on, v, n = ev[i]
            i += 1
            if on:
                lo, hi = freq_words(mid(n))
                s.write(v << 5 | 1, lo)
                s.write(v << 5 | 2, hi)
                s.gate |= 1 << v
            else:
                s.gate &= ~(1 << v)
        nxt = min(total, ev[i][0] if i < len(ev) else total)
        nxt = max(nxt, pos + 1)
        l, r = s.render(nxt - pos)
        out_l.extend(l)
        out_r.extend(r)
        pos = nxt
    os.makedirs('../build', exist_ok=True)
    name = 'dry' if is_dry else 'extras' if is_extras else 'heavy' if is_heavy else 'wet'
    path = '../build/demo_%s%s.wav' % (name, '_os%d' % os_ if os_ > 1 else '')
    pcm = array('h')
    for a, b in zip(out_l, out_r):
        pcm.append(a)
        pcm.append(b)
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, peak %d of 32767, %d samples clipped, %.0f s to render"
          % (os.path.abspath(path), total / FS, s.peak, s.clipped, time.time() - t0))


if __name__ == '__main__':
    main()
