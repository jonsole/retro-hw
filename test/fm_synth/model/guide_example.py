"""The listings of docs/guide/fm_synth.md, played on the model: if this sounds right, and the check
passes, the guide's listings are right.

    python guide_example.py                 build/guide_example.wav, 12 seconds
    python guide_example.py vec <file>      a vector file for the bench: every part at once, on the
                                            parts it uses on and the rest off, to measure what it costs
    python guide_example.py check [guide]   the guide's listings and definitions against the words
                                            played here
"""
import os
import re
import sys
import wave
from array import array

from fm3_model import FmSynth3, FS

SINE, SAW, TRIANGLE, PULSE, NOISE, WAVETABLE, STEADY = range(7)
BEND, PITCH, LEVEL, TIMES = range(4)
NOT_HEARD = -1
USE_FILTER, TO_AMP, SOFT = 1, 2, 0

# ---------------------------------------------------------------- the guide's names (its "Definitions Used in the Listings")
NAMES = dict(
    NOTE=lambda n: 0x000 + 2 * n, ENV=lambda e: 0x040 + 2 * e, GEN=lambda i: 0x100 + 8 * i,
    CHAN=lambda c: 0x200 + 8 * c, BQ=lambda k: 0x290 + 10 * k,
    FREQ_LO=0, FREQ_HI=1, ADSR=0, ENOTE=1, GA=0, GB=1, GC=2, GD=3, GE=4, GF=5, GG=6,
    CCTRL=0, VOL=1, FMIX=2, FCUT=3, FRES=4, FSRC=5, CSEND=6, B0=0, B1=2, B2=4, A1=6, A2=8,
    MVOL=0x280, MDIST=0x281, MCTRL=0x282, AMPVOL=0x283, FBAMT=0x284, FBDLY=0x285, FBSRC=0x286,
    DLBASE_LO=0x287, DLBASE_HI=0x288,
    ENVON_LO=0x300, ENVON_HI=0x301, GENON_LO=0x302, GENON_HI=0x303, CHANON=0x304, AMP_NODE=73)
MVOL, MCTRL, AMPVOL, FBAMT, FBDLY = (NAMES[k] for k in ('MVOL', 'MCTRL', 'AMPVOL', 'FBAMT', 'FBDLY'))


# ---------------------------------------------------------------- how the listings' words are put together
def gen_node(i):
    return 1 + i


def env_node(e):
    return 33 + e


def drive(shape, amount):
    return shape << 2 | amount << 4


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def set_note(n, hz):
    f = round(hz * 2 ** 24 / FS)
    return [(0x000 + 2 * n, f & 0xFFFF), (0x001 + 2 * n, f >> 16)]


def set_envelope(e, attack, decay, sustain, release, note):
    return [(0x040 + 2 * e, attack | decay << 4 | sustain << 8 | release << 12), (0x041 + 2 * e, note)]


def set_generator(i, wave_, mult, level, note, env, channel):
    return [(0x100 + 8 * i, wave_ | mult << 3 | 1 << 9), (0x102 + 8 * i, level),
            (0x103 + 8 * i, note | env << 4 | (channel + 1) << 9)]


def set_input(i, which, node, what, amount):
    return [(0x104 + 8 * i + which, node | what << 7 | (amount & 0x7F) << 9)]


def set_channel(c, flags, left, right):
    return [(0x200 + 8 * c, flags), (0x201 + 8 * c, left | right << 8)]


def set_filter(c, cutoff, resonance, node, amount):
    return [(0x202 + 8 * c, 0x000F), (0x203 + 8 * c, cutoff), (0x204 + 8 * c, resonance | (amount & 0xFF) << 8),
            (0x205 + 8 * c, node)]


def set_biquad(k, *five):
    return [w for j, v in enumerate(five) for w in ((0x290 + 10 * k + 2 * j, v & 0xFFFF), (0x291 + 10 * k + 2 * j, (v >> 16) & 0xFF))]


# ---------------------------------------------------------------- the guide's listings, 1 to 6
SETUP = [(MVOL, 32)]

FIRST = (set_note(0, 440.0)                             # one note: a sine with an envelope, in channel 0
         + set_envelope(0, 13, 8, 10, 9, 0)
         + set_generator(0, SINE, 1, 255, 0, 0, 0)
         + set_channel(0, 0, 64, 64))

VIBRATO = (set_note(15, 5.5)                            # a slow generator moves generator 0's pitch
           + set_envelope(5, 6, 0, 15, 8, 0)
           + set_generator(6, SINE, 1, 3, 15, 5, NOT_HEARD)
           + set_input(0, 0, gen_node(6), PITCH, 16))

BELL = (set_note(1, midi(72))                           # two generators: one bends the other (FM)
        + set_envelope(1, 15, 4, 0, 5, 1)
        + set_envelope(2, 15, 3, 0, 5, 1)
        + set_generator(1, SINE, 7, 90, 1, 1, NOT_HEARD)
        + set_generator(2, SINE, 2, 150, 1, 2, 1)
        + set_input(2, 0, gen_node(1), BEND, 32)
        + set_channel(1, 0, 64, 64))

BASS = (set_note(2, 55.0)                               # three generators through a distortion and a swept filter
        + set_envelope(3, 15, 4, 12, 9, 2)
        + set_envelope(4, 15, 7, 1, 8, 2)
        + set_generator(3, SAW, 1, 90, 2, 3, 2)
        + set_generator(4, SAW, 1, 90, 2, 3, 2)
        + [(0x122, 90 | 6 << 8)]                        # generator 4 again: LEVEL 90, and DETUNE 6
        + set_generator(5, PULSE, 1, 60, 2, 3, 2)
        + [(0x129, 1024)]                               # generator 5's pulse: a quarter wide
        + set_channel(2, USE_FILTER | drive(SOFT, 5), 60, 60)
        + set_filter(2, 450, 9, env_node(4), 100))

ECHO = (set_biquad(1, 0x011874, 0x0230E8, 0x011874, 0x99F842, 0x2A698F)     # a low-pass at 2.2 kHz
        + [(MCTRL, 6),                                  # biquad 1 on, and in the echo's loop
           (AMPVOL, 30),
           (FBDLY, 12000),                              # a quarter of a second
           (FBAMT, 15872),                              # each repeat a little under half
           (0x208, TO_AMP)])                            # the bell's channel to the amp

ON = [(0x300, 0x003F), (0x301, 0),                      # envelopes 0 to 5 on, the rest off
      (0x302, 0x007F), (0x303, 0),                      # generators 0 to 6
      (0x304, 0x0107)]                                  # channels 0 to 2, and the amp

LISTINGS = {1: SETUP + FIRST, 2: VIBRATO, 3: BELL, 4: BASS, 5: ECHO, 6: ON}

# The words these come to: the ones played on the core
assert dict(FIRST) == {0x000: 0x58BF, 0x001: 2, 0x040: 0x9A8D, 0x041: 0, 0x100: 0x0208, 0x102: 0xFF, 0x103: 0x0200,
                       0x200: 0, 0x201: 0x4040}
assert dict(VIBRATO) == {0x01E: 0x0782, 0x01F: 0, 0x04A: 0x8F06, 0x04B: 0, 0x130: 0x0208, 0x132: 3, 0x133: 0x005F,
                         0x104: 0x2087}
assert dict(BELL) == {0x002: 0xCA6A, 0x003: 2, 0x042: 0x504F, 0x043: 1, 0x044: 0x503F, 0x045: 1, 0x108: 0x0238,
                      0x10A: 0x5A, 0x10B: 0x0011, 0x110: 0x0210, 0x112: 0x96, 0x113: 0x0421, 0x114: 0x4002,
                      0x208: 0, 0x209: 0x4040}
assert dict(BASS) == {0x004: 0x4B18, 0x005: 0, 0x046: 0x9C4F, 0x047: 2, 0x048: 0x817F, 0x049: 2, 0x118: 0x0209,
                      0x11A: 0x5A, 0x11B: 0x0632, 0x120: 0x0209, 0x122: 0x065A, 0x123: 0x0632, 0x128: 0x020B,
                      0x129: 0x0400, 0x12A: 0x3C, 0x12B: 0x0632, 0x210: 0x0051, 0x211: 0x3C3C, 0x212: 0x000F,
                      0x213: 450, 0x214: 0x6409, 0x215: 37}
assert dict(ECHO) == {0x29A: 0x1874, 0x29B: 0x01, 0x29C: 0x30E8, 0x29D: 0x02, 0x29E: 0x1874, 0x29F: 0x01, 0x2A0: 0xF842,
                      0x2A1: 0x99, 0x2A2: 0x698F, 0x2A3: 0x2A, 0x282: 6, 0x283: 30, 0x285: 12000, 0x284: 15872,
                      0x208: 2}


def freq(hz):
    f = round(hz * 2 ** 24 / FS)
    return f & 0xFFFF, f >> 16


def check(path):
    """The guide's listings (the C blocks that start "/* Listing n:") and its #defines against the above."""
    text = open(path, encoding='utf-8').read()
    bad = 0
    found = {}
    for n, body in re.findall(r"```c\n/\* Listing (\d+):[^\n]*\n(.*?)```", text, re.S):
        words = {}
        for a, v in re.findall(r"fm_write\((.*),\s*(\w+)\s*\);", body):
            a, v = eval(a, {'__builtins__': {}}, NAMES), int(v, 0)
            if words.get(a, v) != v:
                print("listing %s: 0x%03X is written twice, with 0x%04X and 0x%04X" % (n, a, words[a], v))
                bad += 1
            words[a] = v
        found[int(n)] = words
    for n, want in sorted(LISTINGS.items()):
        want, got = dict(want), found.get(n)
        if got is None:
            print("listing %d: not in the guide" % n)
            bad += 1
            continue
        for a in sorted(set(want) | set(got)):
            if want.get(a) != got.get(a):
                print("listing %d: 0x%03X is %s in the guide and %s here" % (
                    n, a, *("nothing" if x is None else "0x%04X" % x for x in (got.get(a), want.get(a)))))
                bad += 1
    for n in sorted(set(found) - set(LISTINGS)):
        print("listing %d: in the guide and not here" % n)
        bad += 1
    defs = re.findall(r"^#define\s+(\w+)\s+(0x[0-9A-Fa-f]+|\d+)\s*$", text, re.M)
    for name, v in defs:
        if NAMES.get(name) != int(v, 0):
            print("#define %s: %s in the guide and %s here" % (
                name, v, "0x%03X" % NAMES[name] if isinstance(NAMES.get(name), int) else "not a number"))
            bad += 1
    print("guide: %d listings, %d words, %d definitions; %s" % (
        len(found), sum(len(w) for w in found.values()), len(defs), "%d wrong" % bad if bad else "all as played"))
    return bad


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'check':
        here = os.path.dirname(os.path.abspath(__file__))
        path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, '..', '..', '..', 'docs', 'guide', 'fm_synth.md')
        sys.exit(1 if check(path) else 0)

    if len(sys.argv) > 2 and sys.argv[1] == 'vec':
        s = FmSynth3()
        s.dlen = 10
        s.write(0x280, 0)                                # (as the core is when configured)
        s.write(0x283, 0)
        out = []
        for a, v in SETUP + FIRST + VIBRATO + BELL + BASS + ECHO + ON:
            s.write(a, v)
            out.append("0 %x %x" % (a, v))
        for g, n in ((7, 1500), (0, 500)):
            s.gate = g
            out.append("2 %x 0" % g)
            for _ in range(n):
                l, r = s.sample()
                out.append("3 %x %x" % (l & 0xFFFF, r & 0xFFFF))
        out.append("4 0 0")
        open(sys.argv[2], 'w').write('\n'.join(out) + '\n')
        return

    s = FmSynth3()
    ls, rs = [], []

    def play(seconds):
        l, r = s.render(int(seconds * FS))
        ls.extend(l)
        rs.extend(r)

    def put(words):
        for a, v in words:
            s.write(a, v)

    def note(n, hz):
        lo, hi = freq(hz)
        s.write(2 * n, lo)
        s.write(2 * n + 1, hi)

    put(SETUP)
    put(FIRST)                                           # 0 s: the first sound, twice
    for _ in range(2):
        s.gate = 1
        play(0.6)
        s.gate = 0
        play(0.4)
    put(VIBRATO)                                         # 2 s: with vibrato, held
    s.gate = 1
    play(1.6)
    s.gate = 0
    play(0.4)
    put(BELL)                                            # 4 s: the bell
    for hz in (523.25, 659.25, 783.99):
        note(1, hz)
        s.gate = 2
        play(0.3)
        s.gate = 0
        play(0.2)
    play(0.5)
    put(BASS)                                            # 6 s: the bass
    for hz in (55, 55, 65.41, 49):
        note(2, hz)
        s.gate = 4
        play(0.35)
        s.gate = 0
        play(0.15)
    put(ECHO)                                            # 8 s: bass and bell together, the bell with its echo
    for k, hz in enumerate((55, 55, 65.41, 49)):
        note(2, hz)
        note(1, (523.25, 783.99, 659.25, 1046.5)[k])
        s.gate = 6
        play(0.35)
        s.gate = 0
        play(0.15)
    play(2.0)

    os.makedirs('../build', exist_ok=True)
    path = '../build/guide_example.wav'
    pcm = array('h')
    for x, y in zip(ls, rs):
        pcm.append(x)
        pcm.append(y)
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("wrote %s: %.1f s, peak %d, %d samples clipped" % (os.path.abspath(path), len(ls) / FS, s.peak, s.clipped))
    for name, a, b in (("first", 0, 2), ("vibrato", 2, 4), ("bell", 4, 6), ("bass", 6, 8), ("both, with echo", 8, 12)):
        seg = ls[a * FS:b * FS]
        print("  %-16s peak %5d" % (name, max(abs(v) for v in seg)))


if __name__ == '__main__':
    main()
