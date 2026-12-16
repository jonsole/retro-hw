"""The range of the synth as it is: sixteen sounds one after another, to build/gallery.wav.

    python gallery.py

Each sound is only settings (and, where marked, FREQ or cutoff writes every 5 ms, which a machine's
interrupt would make: the core has no LFO or pitch envelope). Each is brought to the same peak
level afterwards so quiet and loud ones can be compared; nothing else is done to the sound.
The list printed at the end says when each one starts.
"""
import math
import os
import time
import wave
from array import array

from fm_synth_model import FmSynth, FS
from demo import SINE, SAW, TRI, PULSE, NOISE, env, freq_words, mid, op, voice, idle
import guitar as G
import wavetable as W
from harmonics import vowel

WT = 5
BLOCK = 240


def setf(s, v, hz):
    lo, hi = freq_words(hz)
    s.write(v << 5 | 1, lo)
    s.write(v << 5 | 2, hi)


def fresh(nv, os_=1):
    s = FmSynth(nv=nv, os_=os_)
    for v in range(8):
        idle(s, v)
    return s


def notes_of(chords, t0=0.0, step=1.0, ln=0.95):
    """chords: a list of tuples of midi notes, one voice each."""
    ev = []
    for k, ch in enumerate(chords):
        for v, n in enumerate(ch):
            ev.append((t0 + k * step, v, mid(n), ln))
    return ev


# ---------------------------------------------------------------- the sounds
# each returns (synth, events (start s, voice, hz, length s), seconds, callback(s, t) or None)

def epiano():
    s = fresh(4)
    for v in range(4):
        voice(s, v, 4, vl=58, vr=44)
        op(s, v, 0, SINE, 1, 70, env(15, 8, 0, 9))
        op(s, v, 1, SINE, 1, 170, env(15, 5, 4, 8))
        op(s, v, 2, SINE, 14, 40, env(15, 11, 0, 10))
        op(s, v, 3, SINE, 1, 120, env(15, 5, 4, 8), det=5)
    ev = [(0.2 * i, i, mid(n), 0.9) for i, n in enumerate((60, 64, 67, 72))]
    ev += [(1.3, i, mid(n), 1.1) for i, n in enumerate((57, 60, 64, 69))]
    return s, ev, 3.0, None


def bell():
    s = fresh(3)
    for v in range(3):
        voice(s, v, 4, vl=40, vr=60)
        op(s, v, 0, SINE, 7, 90, env(15, 4, 0, 4))
        op(s, v, 1, SINE, 2, 130, env(15, 4, 0, 4))
        op(s, v, 2, SINE, 5, 60, env(15, 4, 0, 5))
        op(s, v, 3, SINE, 1, 100, env(15, 3, 0, 4))
    return s, [(0.0, 0, mid(79), 0.3), (0.5, 1, mid(84), 0.3), (1.0, 2, mid(76), 0.3)], 3.2, None


def organ():
    s = fresh(4)
    for v in range(4):
        voice(s, v, 7)
        op(s, v, 0, SINE, 0, 180, env(15, 0, 15, 13))
        op(s, v, 1, SINE, 1, 200, env(15, 0, 15, 13))
        op(s, v, 2, SINE, 2, 120, env(15, 0, 15, 13))
        op(s, v, 3, SINE, 4, 80, env(15, 0, 15, 13))
    return s, notes_of([(60, 64, 67, 72), (60, 65, 69, 72), (59, 62, 67, 74), (60, 64, 67, 72)], step=0.7, ln=0.66), 3.0, None


def brass():
    s = fresh(3)
    for v in range(3):
        voice(s, v, 4, fb=3)
        op(s, v, 0, SINE, 1, 85, env(10, 6, 9, 9))               # the brightness swells in after the note
        op(s, v, 1, SINE, 1, 200, env(11, 4, 13, 9))
        op(s, v, 2, SINE, 1, 75, env(10, 6, 9, 9), det=4)
        op(s, v, 3, SINE, 1, 160, env(11, 4, 13, 9), det=-4)
    ev = notes_of([(55, 60, 64)], 0.0, ln=0.22) + notes_of([(55, 60, 64)], 0.3, ln=0.22) + notes_of([(60, 64, 67)], 0.6, ln=1.3)
    return s, ev, 2.4, None


def strings():
    s = fresh(3)
    for v in range(3):
        voice(s, v, 7, route=2)
        op(s, v, 0, SAW, 1, 60, env(6, 3, 13, 6))
        op(s, v, 1, SAW, 1, 60, env(6, 3, 13, 6), det=7)
        op(s, v, 2, SAW, 1, 60, env(6, 3, 13, 6), det=-7)
        op(s, v, 3, TRI, 0, 70, env(6, 3, 13, 6))
    s.write(0x108, 15)
    s.write(0x109, G.cut_for(2200))
    s.write(0x10A, 2)
    s.write(0x10B, 0xFF0F)
    s.write(0x10D, 64 | 64 << 8)
    return s, notes_of([(55, 62, 67), (53, 60, 65)], step=1.7, ln=1.6), 4.0, None


def flute():
    s = fresh(1)
    voice(s, 0, 6)
    op(s, 0, 0, SINE, 1, 25, env(11, 5, 8, 9))
    op(s, 0, 1, SINE, 1, 220, env(10, 4, 13, 9))
    op(s, 0, 2, NOISE, 1, 28, env(12, 9, 3, 10))                  # breath
    op(s, 0, 3, SINE, 2, 30, env(10, 4, 12, 9))
    mel = [(0.0, 79, 0.36), (0.4, 81, 0.36), (0.8, 83, 0.36), (1.2, 84, 1.3)]
    ev = [(t, 0, mid(n), ln) for t, n, ln in mel]

    def cb(s, t):                                                 # vibrato on the last note, by software
        if t > 1.4:
            setf(s, 0, mid(84) * (1 + 0.005 * min(1.0, (t - 1.4) / 0.3) * math.sin(2 * math.pi * 5.2 * t)))
    return s, ev, 2.9, cb


def clean_guitar():
    s = fresh(6)
    G.tables(s)
    for v in range(6):
        G.string_wt(s, v, route=0, bright=0, scale=4)
    return s, [(0.16 * i, i, mid(n), 1.6) for i, n in enumerate((40, 47, 52, 55, 59, 64))], 3.0, None


def distorted_guitar():
    s = fresh(3, os_=2)
    G.patches(s, wt=True)
    ev = []
    for k in range(4):
        ev += notes_of([(40, 47, 52)], 0.25 * k, ln=0.19)
    ev += notes_of([(43, 50, 55)], 1.0, ln=0.45) + notes_of([(45, 52, 57)], 1.5, ln=1.1)
    return s, ev, 2.9, None


def sid_bass():
    s = fresh(1)
    voice(s, 0, 7, route=1, shape=0, drv=7)
    op(s, 0, 0, SAW, 1, 130, env(14, 5, 12, 9))
    op(s, 0, 1, PULSE, 1, 70, env(14, 5, 12, 9), det=6, pw=1024)
    s.write(0x100, 15)
    s.write(0x101, 500)
    s.write(0x102, 9 | (90 << 8))
    s.write(0x103, env(15, 6, 3, 8))
    s.write(0x104, 0x01)
    s.write(0x105, 64 | 64 << 8)
    return s, [(0.2 * k, 0, mid(n), 0.16) for k, n in enumerate((33, 33, 45, 33, 36, 36, 48, 36))], 1.9, None


def choir():
    s = fresh(3)
    W.load(s, 0, W.from_harmonics(vowel(196.0, ((700, 130), (1150, 150), (2600, 300)), 20)))
    for v in range(3):
        voice(s, v, 7)
        op(s, v, 0, WT, 1, 150, env(7, 3, 13, 6), pw=0)
        op(s, v, 1, WT, 1, 110, env(7, 3, 13, 6), pw=0, det=6)
    return s, notes_of([(55, 60, 64), (53, 60, 65)], step=1.6, ln=1.5), 3.6, None


def drums():
    s = fresh(4)
    voice(s, 0, 7)                                                # kick
    op(s, 0, 0, SINE, 1, 255, env(15, 9, 0, 9))
    voice(s, 1, 7, vl=50, vr=50)                                  # snare: noise and a tone
    op(s, 1, 0, NOISE, 15, 200, env(15, 10, 0, 10))
    op(s, 1, 1, SINE, 1, 120, env(15, 11, 0, 11))
    voice(s, 2, 7, route=1)                                       # hat: noise through a high-pass
    op(s, 2, 0, NOISE, 15, 200, env(15, 13, 0, 13))
    s.write(0x100, 15 << 8)
    s.write(0x101, G.cut_for(7000))
    s.write(0x102, 2)
    s.write(0x103, 0xFF0F)
    s.write(0x105, 30 | 44 << 8)
    voice(s, 3, 7, vl=60, vr=40)                                  # tom
    op(s, 3, 0, SINE, 1, 230, env(15, 8, 0, 8))
    ev, hits = [], []
    for bar in range(2):
        t0 = bar * 2.0
        for b in (0, 1.0, 1.25):
            ev.append((t0 + b, 0, 150.0, 0.2)); hits.append((t0 + b, 0, 50.0, 100.0, 0.02))
        for b in (0.5, 1.5):
            ev.append((t0 + b, 1, 190.0, 0.2))
        for k in range(8):
            ev.append((t0 + k * 0.25, 2, 500.0, 0.05))
    for k, f in enumerate((220.0, 175.0, 130.0)):
        ev.append((3.5 + k * 0.125, 3, f, 0.1)); hits.append((3.5 + k * 0.125, 3, f * 0.6, f * 0.4, 0.05))

    def cb(s, t):                                                 # the falling pitch of kick and tom, by software
        for start, v, base, drop, tau in hits:
            if 0 <= t - start < 0.3:
                setf(s, v, base + drop * math.exp(-(t - start) / tau))
    return s, ev, 4.3, cb


def laser():
    s = fresh(1)
    voice(s, 0, 4)
    op(s, 0, 0, SINE, 3, 120, env(15, 8, 0, 9))
    op(s, 0, 1, SINE, 1, 255, env(15, 9, 0, 10))
    starts = (0.0, 0.35, 0.7)

    def cb(s, t):
        for st in starts:
            if 0 <= t - st < 0.3:
                setf(s, 0, 200.0 + 2800.0 * math.exp(-(t - st) / 0.05))
    return s, [(st, 0, 3000.0, 0.2) for st in starts], 1.3, cb


def wind():
    s = fresh(1)
    voice(s, 0, 7, route=1)
    op(s, 0, 0, NOISE, 15, 255, env(5, 0, 15, 5))
    s.write(0x100, 15 << 4)                                       # band-pass
    s.write(0x102, 9)
    s.write(0x103, 0xFF0F)
    s.write(0x105, 64 | 64 << 8)

    def cb(s, t):                                                 # the cutoff wanders, by software
        s.write(0x101, G.cut_for(900.0 * 2 ** (0.9 * math.sin(2 * math.pi * 0.45 * t) + 0.3 * math.sin(2 * math.pi * 1.3 * t))))
    return s, [(0.0, 0, 500.0, 2.4)], 3.4, cb


def explosion():
    s = fresh(2)
    voice(s, 0, 7, route=1, shape=1, drv=9)                       # low, slow noise, hard clipped
    op(s, 0, 0, NOISE, 4, 255, env(15, 4, 0, 4))
    voice(s, 1, 7, route=1)                                       # the crack at the start
    op(s, 1, 0, NOISE, 15, 255, env(15, 9, 0, 9))
    s.write(0x100, 15)
    s.write(0x102, 3)
    s.write(0x103, 0xFF0F)
    s.write(0x105, 64 | 64 << 8)

    def cb(s, t):
        s.write(0x101, G.cut_for(90.0 + 3000.0 * math.exp(-t / 0.35)))
    return s, [(0.0, 0, 60.0, 0.3), (0.0, 1, 500.0, 0.1)], 2.6, cb


def clang():
    s = fresh(2)
    for v in range(2):
        voice(s, v, 0, fb=6)
        op(s, v, 0, SINE, 11, 200, env(15, 5, 0, 5))
        op(s, v, 1, SINE, 7, 180, env(15, 5, 0, 5))
        op(s, v, 2, TRI, 3, 150, env(15, 4, 0, 4), ring=1)
        op(s, v, 3, SINE, 1, 255, env(15, 4, 0, 4))
    return s, [(0.0, 0, 220.0, 0.2), (0.9, 1, 147.0, 0.2)], 2.4, None


def siren():
    s = fresh(1)
    voice(s, 0, 7)
    op(s, 0, 0, TRI, 1, 255, env(13, 0, 15, 11))

    def cb(s, t):
        setf(s, 0, 850.0 + 350.0 * math.sin(2 * math.pi * 1.2 * t))
    return s, [(0.0, 0, 850.0, 2.2)], 2.6, cb


SOUNDS = [("electric piano", epiano), ("bell", bell), ("organ", organ), ("brass", brass), ("strings", strings),
          ("flute", flute), ("clean guitar", clean_guitar), ("distorted guitar", distorted_guitar),
          ("filtered bass", sid_bass), ("choir", choir), ("drums", drums), ("laser", laser), ("wind", wind),
          ("explosion", explosion), ("metal clang", clang), ("siren", siren)]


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
    for name, fn in SOUNDS:
        s, ev, secs, cb = fn()
        ls, rs = render(s, ev, secs, cb)
        peak = max(max(map(abs, ls)), max(map(abs, rs)), 1)
        k = 24000.0 / peak
        index.append((name, len(pcm) / 2 / FS, peak))
        for a, b in zip(ls, rs):
            pcm.append(int(a * k))
            pcm.append(int(b * k))
        pcm.extend([0] * (2 * int(0.3 * FS)))
    os.makedirs('../build', exist_ok=True)
    path = '../build/gallery.wav'
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    for name, at, peak in index:
        print("%2d:%04.1f  %-18s (peak before levelling %5d)" % (at // 60, at % 60, name, peak))
    print("wrote %s: %.1f s, %.0f s to render" % (os.path.abspath(path), len(pcm) / 2 / FS, time.time() - t0))


if __name__ == '__main__':
    main()
