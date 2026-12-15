"""Random settings, gates and wavetables for the core's testbench, and what fm3_model.py makes of
them: one line a step, in hex.

    python gen_vectors.py <seed> <samples> <file>

    0 aaa dddd   write dddd to the setting at aaa
    1 aaa dddd   write dddd to wavetable sample aaa
    2 gggg 0     the gates
    3 llll rrrr  one output sample is made; it must be this
    4 0 0        the end

A fourth argument holds the vectors to an earlier stage of the core: 1 no channel has a DRIVE,
a FILT or AMP; 2 none has AMP, and the amp's settings stay 0; 3 every part stays on.
"""
import random
import sys

from fm3_model import FmSynth3, A_NOTE, A_ENV, A_GEN, A_CH, A_OUT, A_ON
from fm_synth_model import cutoff_hz

PER_SAMPLE = 700                        # writes the bench has time for between two samples
STAGE = 4                               # 1: no channel has a DRIVE or a FILT (the core's first stage)
AMPL = False                            # every fourth seed: the amp past its limits
LOUD = False                            # every fourth seed: generators at full level into few channels that
                                        # send to themselves, and resonant filters, to reach every limit


def node(rnd):
    r = rnd.random()
    if r < 0.45:
        return rnd.randint(1, 32)       # a generator
    if r < 0.7:
        return rnd.randint(33, 64)      # an envelope
    if r < 0.92:
        return rnd.randint(65, 73)      # a channel, the amp
    return rnd.randint(74, 127)         # none


def freq(rnd):
    r = rnd.random()
    if r < 0.6:
        hz = 30.0 * 2 ** rnd.uniform(0, 7.5)
    elif r < 0.85:
        hz = rnd.uniform(0.2, 20.0)
    else:
        return rnd.getrandbits(24)
    return round(hz / 48000 * 2 ** 24)


def word(rnd, a):
    """A random value for the setting at a."""
    if a < A_ENV:
        f = freq(rnd)
        return (f >> 16) if a & 1 else f & 0xFFFF
    if a < 0x80:
        if a & 1:
            return rnd.randint(0, 15) | (node(rnd) << 4 if rnd.random() < 0.15 else 0)
        if LOUD:
            return 0x0F0F | rnd.getrandbits(4) << 4 | rnd.getrandbits(4) << 12
        return rnd.getrandbits(16) if rnd.random() < 0.7 else rnd.choice((0x8F0F, 0xA08F, 0x9A8C, 0xF00F, 0x0000))
    if A_GEN <= a < A_CH:
        w = a & 7
        if w == 0:
            v = rnd.randint(0, 7) | rnd.randint(0, 15) << 3 | rnd.getrandbits(3) << 7
            return v | (rnd.randint(1, 7) << 10 if rnd.random() < 0.3 else 0) | (rnd.getrandbits(3) << 13 if rnd.random() < 0.1 else 0)
        if w == 2 and LOUD:
            return 255
        if w == 3 and LOUD:
            return rnd.randint(0, 15) | rnd.randint(0, 31) << 4 | rnd.randint(1, 3) << 9
        if w == 2:
            return rnd.choice((0, rnd.randint(1, 255), rnd.randint(1, 255), 255)) | (rnd.getrandbits(8) << 8 if rnd.random() < 0.5 else 0)
        if w == 3:
            return rnd.randint(0, 15) | rnd.randint(0, 31) << 4 | rnd.choice((0, 0) + tuple(range(1, 11))) << 9
        if w in (4, 5, 6):
            if rnd.random() < 0.55:
                return 0
            amt = rnd.choice((32, 32, 1, 2, 16, 63, -64 & 0x7F, rnd.getrandbits(7)))
            return node(rnd) | rnd.randint(0, 3) << 7 | amt << 9
        return rnd.getrandbits(16)
    if A_CH <= a < A_CH + 64:
        w = a & 7
        if LOUD and w == 0:
            return 1 | (rnd.randint(1, 15) << 4 | rnd.randint(0, 3) << 2 if rnd.random() < 0.2 else 0)
        if LOUD and w == 4:
            return rnd.choice((15, 15, 12, 8)) | (rnd.getrandbits(8) << 8 if rnd.random() < 0.3 else 0)
        if LOUD and w == 6:
            return (1 + (a >> 3 & 7)) | rnd.choice((127, 127, 120, -128 & 0xFF)) << 8
        if w == 0:
            v = (rnd.randint(1, 9) << 8) if rnd.random() < 0.3 else 0
            if STAGE < 2:
                return v
            if rnd.random() < 0.6:
                v |= rnd.randint(1, 15) << 4 | rnd.randint(0, 3) << 2      # DRIVE, SHAPE
            return v | (rnd.random() < 0.6) | (2 if STAGE >= 3 and rnd.random() < 0.35 else 0)    # FILT, AMP
        if w == 1:
            return rnd.randint(0, 80) | rnd.randint(0, 80) << 8
        if w == 3:
            return rnd.choice((rnd.randint(0, 2047), rnd.randint(0, 2047), 0, 2047, rnd.getrandbits(16)))
        if w == 4:
            return rnd.randint(0, 15) | (rnd.getrandbits(8) << 8 if rnd.random() < 0.6 else 0)
        if w == 5:
            return node(rnd)
        if w == 6:
            return (rnd.randint(1, 9) | rnd.getrandbits(8) << 8) if rnd.random() < 0.3 else 0
        return rnd.getrandbits(16)
    if a == A_OUT:
        return rnd.randint(4, 60)
    if a == A_OUT + 1:                  # MDIST
        return (rnd.randint(1, 15) << 4 | rnd.randint(0, 3)) if rnd.random() < 0.6 else 0
    if a == A_OUT + 2:                  # MCTRL
        return rnd.randint(0, 7)
    if a == A_OUT + 3:                  # AMPVOL
        return rnd.randint(0, 64)
    if a == A_OUT + 4:                  # FBAMT
        return rnd.choice((0, 300, -300 & 0xFFFF, 20000, 32000, rnd.getrandbits(16)))
    if a == A_OUT + 5:                  # FBDLY
        return rnd.choice((0, 1, 2, rnd.randint(1, 200), rnd.getrandbits(16)))
    if a == A_OUT + 6:                  # FBSRC
        return node(rnd) if rnd.random() < 0.4 else 0
    if A_OUT + 0x10 <= a < A_OUT + 0x24:    # a biquad's five numbers, 24 bits each, of 2^22
        i, hi = (a - A_OUT - 0x10) % 10 // 2, a & 1
        c = rnd.choice(((1 << 22) if i == 0 else 0, rnd.randint(-(1 << 22), 1 << 22), rnd.randint(-(1 << 20), 1 << 20),
                        rnd.randint(-(1 << 23), (1 << 23) - 1)))
        return (c >> 16) & 0xFF if hi else c & 0xFFFF
    return 0


def new_parts(rnd):
    """Other parts on: of each kind most, or half, or few, or none, or all; now and then one word
    alone is changed. The bits of 0x304 above the amp's mean nothing, and are anything."""
    def bits(n):
        p = rnd.choice((0.8, 0.8, 0.8, 0.5, 0.1, 0.0, 1.0))
        return sum(1 << k for k in range(n) if rnd.random() < p)
    e, g, c = bits(32), bits(32), bits(8) | (rnd.random() < 0.8) << 8 | rnd.getrandbits(7) << 9
    w = [(0, A_ON, e & 0xFFFF), (0, A_ON + 1, e >> 16), (0, A_ON + 2, g & 0xFFFF), (0, A_ON + 3, g >> 16), (0, A_ON + 4, c)]
    return [rnd.choice(w)] if rnd.random() < 0.3 else w


def main():
    global LOUD, AMPL, STAGE
    seed, n, path = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    STAGE = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    LOUD = seed % 4 == 0 and STAGE >= 2
    AMPL = seed % 4 == 3 and STAGE >= 3
    rnd = random.Random(seed)
    s = FmSynth3()
    s.dlen = 10                         # the bench's DLEN
    s.dlmem = len(sys.argv) > 5 and sys.argv[5] == 'mem'     # ... and its delay in the bench's memory
    s.write(A_OUT, 0)                   # as the core is after configuration
    s.write(A_OUT + 3, 0)
    places = list(range(0, 32)) + list(range(A_ENV, A_ENV + 64)) + [a for a in range(A_GEN, A_GEN + 256) if a & 7 < 7] \
        + [a for a in range(A_CH, A_CH + 64) if a & 7 < 7] + [A_OUT]
    if STAGE >= 3:
        places += list(range(A_OUT + 1, A_OUT + 7)) + list(range(A_OUT + 0x10, A_OUT + 0x24))
    todo = [(0, a, word(rnd, a)) for a in places]
    rnd.shuffle(todo)
    if s.dlmem:
        todo += [(0, A_OUT + 7, rnd.randint(0, 2000)), (0, A_OUT + 8, 0)]      # DLBASE
    if LOUD:                            # and 32 pulses at one filter's own frequency, to ring it past its limit
        f = round(cutoff_hz(1810) / 48000 * 2 ** 24)
        todo += [(0, A_NOTE, f & 0xFFFF), (0, A_NOTE + 1, f >> 16), (0, A_ENV, 0x0F0F), (0, A_ENV + 1, 0)]
        for g in range(32):
            todo += [(0, A_GEN + 8 * g + w, d) for w, d in enumerate((3 | 1 << 3, 0x800, 255, 1 << 9, 0, 0, 0))]
        todo += [(0, A_CH + w, d) for w, d in enumerate((1, 0x4040, rnd.getrandbits(12), 1810, 15, 0, 0))]
    if AMPL:                            # 32 pulses straight to the amp, and its second biquad at twice: past the delay's limit
        f = round(440.0 / 48000 * 2 ** 24)
        todo += [(0, A_NOTE, f & 0xFFFF), (0, A_NOTE + 1, f >> 16), (0, A_ENV, 0x0F0F), (0, A_ENV + 1, 0)]
        for g in range(32):
            todo += [(0, A_GEN + 8 * g + w, d) for w, d in enumerate((3 | 1 << 3, 0x800, 255, 1 << 9, 0, 0, 0))]
        todo += [(0, A_CH + w, d) for w, d in enumerate((2, 0x4040, 0, 0, 0, 0, 0))]
        todo += [(0, A_OUT + w, d) for w, d in ((1, 0), (2, 2), (3, 8), (4, 300), (5, 48), (6, 0))]
        todo += [(0, A_OUT + 0x1A + w, d) for w, d in enumerate((0xFFFF, 0x7F, 0, 0, 0, 0, 0, 0, 0, 0))]
    if seed % 2:
        todo += [(1, a, rnd.getrandbits(16)) for a in range(4096)]
    gate, out, sat = 0, [], 0
    for i in range(n):
        for _ in range(rnd.choice((0, 0, 0, 1, 2, 5)) if not todo and not (LOUD and i < 600) and not (AMPL and i < 300) else 0):
            if rnd.random() < 0.9:
                a = rnd.choice(places)
                todo.append((0, a, word(rnd, a)))
            else:
                todo.append((1, rnd.getrandbits(12), rnd.getrandbits(16)))
        if STAGE >= 4 and seed % 4 != 1 and i % 100 == 60 and not todo and not (AMPL and i < 300) and not (LOUD and i < 600):
            todo += new_parts(rnd)
        if i % 400 == 399:              # now and then an instrument's worth at once
            g = rnd.randint(0, 31)
            todo += [(0, A_GEN + 8 * g + w, word(rnd, A_GEN + 8 * g + w)) for w in range(7)]
        for op, a, d in todo[:PER_SAMPLE]:
            out.append("%d %x %x" % (op, a, d))
            if op:
                s.write_wt(a >> 8, a & 255, d)
            else:
                s.write(a, d)
        todo = todo[PER_SAMPLE:]
        if rnd.random() < 0.02 or i == 3:
            gate ^= 1 << rnd.randint(0, 15)
            if rnd.random() < 0.2:
                gate = rnd.getrandbits(16)
            if (LOUD or AMPL) and i == 3:
                gate = 0xFFFF
            out.append("2 %x 0" % gate)
            s.gate = gate
        l, r = s.sample()
        sat += abs(l) == 32767 or abs(r) == 32767 or l == -32768 or r == -32768
        out.append("3 %x %x" % (l & 0xFFFF, r & 0xFFFF))
    out.append("4 0 0")
    open(path, 'w').write('\n'.join(out) + '\n')
    print("seed %d: %d samples, %d of them at full scale, peak %d" % (seed, n, sat, s.peak))


if __name__ == '__main__':
    main()
