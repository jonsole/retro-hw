"""A demonstration of the synth: one piece, 75 seconds, on the bank model (fm3_model.py) through
the driver (driver.py). build/fm_synth_demo.wav.

    python song.py [from_bar to_bar] [on]

on: the driver keeps on only the parts in use (driver.py), and every generator that is on is
worked, as in the core; the file is then fm_synth_demo_on.wav.

120 beats a minute, bars of two seconds, the chords A minor, F, C, G throughout.
  bars  1- 4  opening: a pad of sawtooths whose filters open with each chord, bells, a rising wind
  bars  5-12  groove: drums, a bass whose filter is swept by a generator, a six-generator electric
              piano; from bar 9 a lead with an echo (the amp's loop, a low-pass in it)
  bars 13-20  guitar: wavetable strings through the amp (distortion, two biquads), a lead guitar
              with vibrato; the last chord takes off into feedback
  bars 21-26  quiet: a plucked string (the amp's loop as the string), a choir from a wavetable
  bars 27-34  finale: a bass wobbled by a slow generator, piano, then brass and bells
  bars 35-36  ending: the pad, three generators in a ring struck as metal, an explosion
"""
import math
import os
import sys
import time
import wave
from array import array

from fm3_model import FmSynth3, FS, A_CH, A_OUT
from driver import Driver, LFO_NOTE
from demo import SINE, SAW, PULSE, NOISE, env, mid
import biquad as B
import wavetable as W
from harmonics import vowel

WT, STEADY = 5, 6
BLOCK = 240
BEAT = 0.5
BAR = 4 * BEAT
CHORDS = [(57, 60, 64), (53, 57, 60), (55, 60, 64), (55, 59, 62)]        # A minor, F, C, G
ROOTS = [33, 29, 36, 31]
POWER = [(45, 52, 57), (41, 48, 53), (36, 43, 48), (43, 50, 55)]


def cut_for(hz):
    return round(2047 * math.log(hz / 30.0) / math.log(400.0))


# ---------------------------------------------------------------- instruments
def g(wave_, level, env_, dest=0, **kw):
    return dict(wave=wave_, level=level, env=env_, dest=dest, **kw)


def kick_pitch(t, hz):
    return 50.0 + 100.0 * math.exp(-t / 0.02)


def vibrato(t, hz):
    if t <= 0.18:
        return hz
    return hz * (1 + 0.006 * min(1.0, (t - 0.18) / 0.2) * math.sin(2 * math.pi * 5.5 * t))


KICK = dict(envs=[env(15, 9, 0, 9)], gens=[g(SINE, 255, 0, 1)], pitch=kick_pitch)
SNARE = dict(envs=[env(15, 10, 0, 10), env(15, 11, 0, 11)],
             gens=[g(NOISE, 200, 0, 1, mult=15), g(SINE, 120, 1, 1)])
HAT = dict(envs=[env(15, 13, 0, 13)], gens=[g(NOISE, 200, 0, 2, mult=15)])
PLUCKED = env(15, 4, 12, 9)
BASS = dict(envs=[PLUCKED, env(15, 7, 1, 8)], moves=(3,), mover=3,
            gens=[g(SAW, 90, 0, 3), g(SAW, 90, 0, 3, det=6), g(PULSE, 60, 0, 3, pw=1024), g(STEADY, 255, 1)])
WOBBLE = dict(envs=[env(13, 0, 15, 9), env(15, 0, 15, 10)], moves=(3,), mover=3,
              gens=[g(SAW, 90, 0, 3), g(SAW, 90, 0, 3, det=6), g(PULSE, 60, 0, 3, pw=1024),
                    g(SINE, 255, 1, lfo=1, restart=0)])
PIANO = dict(rel=0.45, envs=[env(15, 8, 0, 9), env(15, 5, 4, 8), env(15, 11, 0, 10), env(15, 10, 0, 10), env(15, 6, 3, 8)],
             gens=[g(SINE, 70, 0), g(SINE, 170, 1, 4, bent_by=(0,)),                    # the body
                   g(SINE, 40, 2, mult=14), g(SINE, 120, 1, 4, bent_by=(2,), det=5),    # the tine
                   g(SINE, 150, 3), g(SINE, 110, 4, 4, bent_by=(4,), det=-4)])          # the bark
BELL = dict(rel=0.7, envs=[env(15, 4, 0, 5), env(15, 3, 0, 5)],
            gens=[g(SINE, 90, 0, mult=7), g(SINE, 150, 1, 4, mult=2, bent_by=(0,))])
PAD = dict(rel=0.3, envs=[env(7, 0, 15, 8)],
           gens=[g(SAW, 56, 0, 5 + k % 2, det=d, restart=0) for k, d in enumerate((-8, -3, 3, 8))])
PADLOW = dict(rel=0.3, envs=[env(7, 0, 15, 8)],
              gens=[g(SAW, 46, 0, 5 + k, det=d, restart=0) for k, d in enumerate((-5, 5))])
OPENER = dict(rel=0.3, envs=[env(4, 0, 15, 8)], gens=[g(STEADY, 255, 0)], moves=(5, 6), mover=0)
CHOIR = dict(rel=0.25, envs=[env(7, 3, 13, 8)],
             gens=[g(WT, 220, 0, 5, table=3, restart=0), g(WT, 170, 0, 6, table=3, det=6, restart=0)])
BRASS = dict(rel=0.2, envs=[env(10, 6, 9, 9), env(11, 4, 13, 9)],
             gens=[g(SINE, 85, 0, fb=3), g(SINE, 200, 1, 4, bent_by=(0,)),
                   g(SINE, 75, 0), g(SINE, 160, 1, 4, bent_by=(2,), det=-4)])
STRING = dict(envs=[env(15, 6, 3, 9), env(15, 3, 8, 8)],
              gens=[g(WT, 136, 0, 7, table=0), g(WT, 104, 1, 7, table=2, det=2)])
GLEAD = dict(envs=[env(15, 6, 3, 9), env(15, 3, 8, 8), env(15, 6, 4, 9)], pitch=vibrato, moves=(8,), mover=2,
             gens=[g(WT, 136, 0, 8, table=1), g(WT, 104, 1, 8, table=2, det=2),
                   g(STEADY, 255, 2)])                                # the pick: bright, then duller
LEAD = dict(envs=[env(12, 6, 8, 8), env(13, 5, 12, 8)], pitch=vibrato,
            gens=[g(SINE, 70, 0, mult=2), g(SINE, 200, 1, 7, bent_by=(0,))])
PLUCK = dict(envs=[env(15, 14, 0, 14)], gens=[g(NOISE, 255, 0, 7, mult=15)])
CLANG = dict(rel=1.6, envs=[env(15, 4, 0, 4)],
             gens=[g(SINE, 150, 0, 8, bent_by=(2,)), g(SINE, 130, 0, mult=3, bent_by=(0,)), g(SINE, 110, 0, mult=7, bent_by=(1,))])
WIND = dict(rel=0.6, envs=[env(4, 0, 15, 7)], gens=[g(NOISE, 255, 0, 8, mult=15)])
BOOM = dict(rel=2.5, envs=[env(15, 4, 0, 4), env(15, 9, 0, 9)],
            gens=[g(NOISE, 255, 0, 8, mult=4), g(NOISE, 255, 1, 8, mult=15)])


# ---------------------------------------------------------------- channels and the amp
HOWL = [587.33, 9.0, 286, 1024, 1152]   # the peak in the loop (Hz, dB), the delay, the feedback of 32768 (most, a second)
# With the amp at this drive the howl starts beside the chord, on one of its notes, at a
# feedback of about 500, has overtaken it by 1000, and above 1500 is a square wave alone.


def chan(s, c, vl=64, vr=64, filt=0, amp=0, shape=0, drive=0, cut=0, res=0, famt=0, lp=15, bp=0, hp=0):
    b = A_CH + 8 * (c - 1)
    s.write(b, filt | amp << 1 | shape << 2 | drive << 4)
    s.write(b + 1, vl | vr << 8)
    s.write(b + 2, lp | bp << 4 | hp << 8)
    s.write(b + 3, cut)
    s.write(b + 4, res | (famt & 0xFF) << 8)
    s.write(b + 6, 0)


def bq(s, k, coefs):
    for i, c in enumerate(coefs):
        s.write(A_OUT + 0x10 + 10 * k + 2 * i, c & 0xFFFF)
        s.write(A_OUT + 0x11 + 10 * k + 2 * i, (c >> 16) & 0xFF)


def amp(s, shape=0, drive=0, mctrl=0, vol=32, fb=0, dly=1):
    s.write(A_OUT + 1, shape | drive << 4)
    s.write(A_OUT + 2, mctrl)
    s.write(A_OUT + 3, vol)
    s.write(A_OUT + 4, fb & 0xFFFF)                               # of 32768
    s.write(A_OUT + 5, dly)


def pad_channels(s):
    chan(s, 5, vl=64, vr=20, filt=1, cut=650, res=3, famt=90)
    chan(s, 6, vl=20, vr=64, filt=1, cut=650, res=3, famt=90)


def choir_channels(s):
    chan(s, 5, vl=64, vr=28)
    chan(s, 6, vl=28, vr=64)
    s.write(A_CH + 8 * 4 + 5, 0)
    s.write(A_CH + 8 * 5 + 5, 0)


def bass_sweep(s):
    chan(s, 3, vl=60, vr=60, filt=1, drive=5, cut=450, res=9, famt=100)


def bass_wobble(s):
    chan(s, 3, vl=60, vr=60, filt=1, drive=5, cut=950, res=9, famt=45)


def fx_wind(s):
    chan(s, 8, vl=30, vr=30, filt=1, cut=600, res=9, lp=0, bp=15)


def fx_boom(s):
    chan(s, 8, vl=64, vr=64, filt=1, shape=1, drive=9, cut=1500, res=3)


def amp_echo(s):
    chan(s, 7, vl=44, vr=58, amp=1)
    bq(s, 1, B.lowpass(2200, 0.7))
    amp(s, mctrl=2 | 4, vol=30, fb=62 << 8, dly=12000)                 # a quarter of a second; the repeats dulled


def amp_guitar(s):
    chan(s, 7, vl=64, vr=64, filt=1, amp=1, cut=cut_for(1800), res=4, lp=15, bp=8)
    chan(s, 8, vl=52, vr=74, filt=1, shape=3, drive=6, cut=cut_for(900), res=3, famt=70)  # the lead
    bq(s, 0, B.lowpass(4000, 0.8))                                # the cabinet
    bq(s, 1, B.peaking(HOWL[0], 6.0, HOWL[1]))                    # what comes back, for the howl
    amp(s, shape=3, drive=14, mctrl=1 | 2 | 4, vol=8, fb=0, dly=HOWL[2])


def amp_string(s):
    chan(s, 7, vl=64, vr=64, amp=1)
    bq(s, 0, B.lowpass(6000, 0.6))
    amp(s, mctrl=1, vol=120, fb=126 << 8, dly=200)


def setup(s):
    W.load(s, 0, W.from_harmonics(W.guitar(32)))
    W.load(s, 1, W.from_harmonics(W.guitar(16)))
    W.load(s, 2, W.from_harmonics(W.guitar(6)))
    W.load(s, 3, W.from_harmonics(vowel(196.0, ((700, 130), (1150, 150), (2600, 300)), 20)))
    s.write(A_OUT, 16)                                            # master volume: a half, levelled afterwards
    chan(s, 1, vl=56, vr=56)                                      # kick and snare
    chan(s, 2, vl=20, vr=32, filt=1, cut=cut_for(7000), res=2, lp=0, hp=15)      # hat
    chan(s, 4, vl=54, vr=42)                                      # piano, bells, brass
    pad_channels(s)
    bass_sweep(s)


# ---------------------------------------------------------------- the tune
def tune():
    """Returns (events, automation): events are (seconds, order, function(driver, synth, t));
    automation is (from, to, function(synth, t)) run every block."""
    ev, auto = [], []

    def at(bar, beat, fn, order=1):
        ev.append((bar * BAR + beat * BEAT, order, fn))

    def play(bar, beat, inst, note, beats, vel=1.0, key=None):
        hz = note if isinstance(note, float) else mid(note)
        at(bar, beat, lambda d, s, t: d.on(t, inst, hz, beats * BEAT, vel, key))

    def ctl(bar, beat, fn):
        at(bar, beat, lambda d, s, t: fn(s), order=0)

    def drums(bar, fill=False, soft=False):
        for b in ((0, 2) if soft or bar % 2 == 0 else (0, 2, 2.5)):
            play(bar, b, KICK, 150.0, 0.4, key='kick')
        if soft:
            return
        for b in (1, 3):
            play(bar, b, SNARE, 190.0, 0.4, key='snare')
        for k in range(8):
            play(bar, k * 0.5, HAT, 500.0, 0.1, vel=1.0 if k % 2 == 0 else 0.6, key='hat')
        if fill:
            for b in (3.25, 3.5, 3.75):
                play(bar, b, SNARE, 190.0, 0.2, vel=0.8, key='snare')

    def bass_riff(bar):
        r = ROOTS[bar % 4]
        for k, off in enumerate((0, 0, 12, 0, 7, 0, 12, 7)):
            play(bar, k * 0.5, BASS, r + off, 0.4, key='bass')

    def bells(bar, every=0.5, vel=0.8):
        c = CHORDS[bar % 4]
        seq = (c[0] + 12, c[1] + 12, c[2] + 12, c[1] + 24, c[2] + 12, c[1] + 12, c[0] + 24, c[2] + 12)
        k, b = 0, 0.0
        while b < 4:
            play(bar, b, BELL, seq[k % 8], 0.3, vel)
            b += every
            k += 1

    def pad(bar, beats=3.2):
        play(bar, 0, OPENER, 55.0, beats)
        for n in CHORDS[bar % 4]:
            play(bar, 0, PAD, n, beats, 1.0)
            play(bar, 0, PADLOW, n - 12, beats)

    # bars 1-4: opening
    for bar in range(4):
        pad(bar)
    bells(1, every=1.0)
    bells(2)
    bells(3)
    ctl(2, 0, fx_wind)
    play(2, 0, WIND, 500.0, 7.4)
    auto.append((2 * BAR, 4 * BAR, lambda s, t: s.write(A_CH + 8 * 7 + 3, cut_for(300.0 * 2 ** (4.2 * (t - 2 * BAR) / (2 * BAR))))))

    # bars 5-12: groove
    for bar in range(4, 12):
        drums(bar, fill=bar in (7, 11))
        bass_riff(bar)
        for n in CHORDS[bar % 4]:
            play(bar, 0, PIANO, n, 1.5)
            play(bar, 2.5, PIANO, n, 0.5, 0.8)
    ctl(8, 0, amp_echo)
    lead = [(8, 0, 76, 1.5), (8, 2, 79, 1), (8, 3, 76, 1), (9, 0, 72, 2), (9, 2.5, 69, 1), (10, 0, 67, 1.5), (10, 2, 72, 1),
            (10, 3, 76, 1), (11, 0, 74, 1.5), (11, 2, 71, 1.5)]
    for bar, b, n, ln in lead:
        play(bar, b, LEAD, n, ln * 0.8, key='lead')

    # bars 13-20: guitar
    def to_guitar(d, s, t):
        d.drop('lead')
        amp_guitar(s)
    at(12, 0, to_guitar, order=0)
    for bar in range(12, 20):
        drums(bar, fill=bar in (15, 19))
        bass_riff(bar)
        last = bar == 19
        for k in range(1 if last else 7):
            ln = 3.9 if last else 0.9 if k == 6 else 0.38
            for i, n in enumerate(POWER[bar % 4]):
                play(bar, k * 0.5, STRING, n, ln, key='string%d' % i)
    glead = [(14, 0, 76, 1.5), (14, 1.5, 74, 0.5), (14, 2, 72, 1), (14, 3, 69, 1), (15, 0, 72, 0.5), (15, 0.5, 74, 0.5), (15, 1, 76, 2.6),
             (16, 0, 79, 1), (16, 1, 76, 1), (16, 2, 72, 1.5), (16, 3.5, 74, 0.5), (17, 0, 76, 0.5), (17, 0.5, 79, 0.5), (17, 1, 81, 2.6),
             (18, 0, 84, 1.5), (18, 1.5, 81, 0.5), (18, 2, 79, 1), (18, 3, 76, 1)]
    for bar, b, n, ln in glead:
        play(bar, b, GLEAD, n, ln * 0.9, key='glead')
    # the last chord: the guitar is turned to its amp, and it takes off
    auto.append((19 * BAR + 0.5, 19 * BAR + 3.3 * BEAT, lambda s, t: s.write(A_OUT + 4, min(HOWL[3], int((t - 19 * BAR - 0.5) * HOWL[4])))))

    def cut_howl(d, s, t):
        # the loop is about to become a string: stop the feedback and the strings now, so that the
        # delay holds silence by then (it is not cleared, and would come round again at the new gain)
        s.write(A_OUT + 4, 0)
        s.write(A_CH + 8 * 7 + 5, 0)
        d.drop('string0', 'string1', 'string2', 'glead')
    at(19, 3.3, cut_howl, order=0)

    # bars 21-26: quiet
    def to_quiet(d, s, t):
        d.drop('string0', 'string1', 'string2', 'glead', 'bass', 'snare', 'hat')
        amp_string(s)
        choir_channels(s)
    at(20, 0, to_quiet, order=0)
    for bar in range(20, 26):
        drums(bar, soft=True)
        c = CHORDS[bar % 4]
        for n in c:
            play(bar, 0, CHOIR, n, 3.4)
        for k, n in enumerate((c[0] - 12, c[2] - 12, c[0], c[1], c[2], c[1], c[0], c[2] - 12)):
            hz = mid(n)
            at(bar, k * 0.5, lambda d, s, t, hz=hz: s.write(A_OUT + 5, round(FS / hz) - 2), order=0)
            play(bar, k * 0.5, PLUCK, 500.0, 0.05, key='pluck')
        if bar >= 22:
            play(bar, 3.5, BELL, c[2] + 24, 0.3, 0.7)

    # bars 27-34: finale
    def to_finale(d, s, t):
        d.drop('pluck')
        amp(s)
        bass_wobble(s)
        d.freq(LFO_NOTE, 4.0)
    at(26, 0, to_finale, order=0)
    at(30, 0, lambda d, s, t: d.freq(LFO_NOTE, 8.0), order=0)
    for bar in range(26, 34):
        drums(bar, fill=bar in (29, 33))
        r = ROOTS[bar % 4]
        play(bar, 0, WOBBLE, r + 12, 1.9, key='bass')
        play(bar, 2, WOBBLE, r + 12 if bar % 2 else r + 19, 1.9, key='bass')
        c = CHORDS[bar % 4]
        if bar < 30:
            for n in c:
                play(bar, 0, PIANO, n, 1.5)
                play(bar, 2.5, PIANO, n, 0.5, 0.8)
        else:
            for b in (0, 1.5, 3):
                for n in c:
                    play(bar, b, BRASS, n + 12, 0.45)
            bells(bar, vel=0.7)

    # bars 35-36: ending
    def to_ending(d, s, t):
        d.drop('bass', 'snare', 'hat')
        pad_channels(s)
        chan(s, 8, vl=56, vr=56)
    at(34, 0, to_ending, order=0)
    pad(34, beats=7.0)
    play(34, 0, KICK, 150.0, 0.4, key='kick')
    play(34, 0, CLANG, 57, 0.4)
    play(34, 0, BELL, 81, 0.4)
    play(34, 2, BELL, 88, 0.4, 0.7)
    ctl(35, 0, fx_boom)
    play(35, 0, BOOM, 60.0, 0.6)
    auto.append((35 * BAR, 37.5 * BAR, lambda s, t: s.write(A_CH + 8 * 7 + 3, cut_for(90.0 + 3000.0 * math.exp(-(t - 35 * BAR) / 0.35)))))
    return sorted(ev, key=lambda e: (e[0], e[1])), auto


SECTIONS = [(0, "opening"), (4, "groove"), (8, "groove with lead and echo"), (12, "guitar"), (20, "quiet"),
            (26, "finale"), (34, "ending")]
END = 37.5 * BAR


def run(t_from=0.0, t_to=END, sound=True, switch=False, each=None):
    """Plays the tune. Without sound it only hands the parts out, to check there are enough.
    each: a function(synth, driver, t) called after every block."""
    s = FmSynth3(os_=2)
    s.fast = not switch
    d = Driver(s, switch)
    setup(s)
    ev, auto = tune()
    total = int(t_to * FS)
    ls, rs, short = [], [], {}
    pos, i = 0, 0
    while pos < total:
        t = pos / FS
        d.tick(t)
        before = d.dropped
        while i < len(ev) and ev[i][0] <= t:
            ev[i][2](d, s, t)
            i += 1
        if d.dropped > before:
            short[int(t // BAR) + 1] = short.get(int(t // BAR) + 1, 0) + d.dropped - before
        for a0, a1, fn in auto:
            if a0 <= t < a1:
                fn(s, t)
        if sound and t + BLOCK / FS > t_from:
            l, r = s.render(min(BLOCK, total - pos))
            ls += l
            rs += r
        if each:
            each(s, d, t)
        pos += BLOCK
    return s, d, ls, rs, short


def main():
    switch = sys.argv[-1] == 'on' and bool(sys.argv.pop())
    a = [int(v) for v in sys.argv[1:3]]
    t0 = time.time()
    s, d, ls, rs, short = run(*((a[0] * BAR, a[1] * BAR) if len(a) == 2 else (0.0, END)), switch=switch)
    peak = max(max(map(abs, ls)), max(map(abs, rs)), 1)
    k = 30000.0 / peak
    pcm = array('h')
    for x, y in zip(ls, rs):
        pcm.append(int(x * k))
        pcm.append(int(y * k))
    os.makedirs('../build', exist_ok=True)
    path = '../build/fm_synth_demo%s%s.wav' % ('_on' if switch else '', '' if len(a) != 2 else '_part')
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    for bar, name in SECTIONS:
        print("%d:%02d  bar %2d  %s" % (bar * BAR // 60, bar * BAR % 60, bar + 1, name))
    print("wrote %s: %.1f s" % (os.path.abspath(path), len(ls) / FS))
    print("peak %d at a master volume of 16, so levelled by %.2f (a master volume of %d); %d samples clipped"
          % (peak, k, round(16 * k), s.clipped))
    print("notes dropped for want of parts: %d %s; most generators in use at once: %d; %.0f s to render"
          % (d.dropped, short or "", d.most, time.time() - t0))
    if switch:
        print("parts on: %d at the most; %d words of on bits written in all" % (d.most_on, d.changes))


if __name__ == '__main__':
    main()
