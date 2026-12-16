"""Does the tune (song.py) fit in a sample's time on the core? It is far too long to run on the
bench, so: the tune is played on the model, each block's cost is reckoned from the parts that are on,
their settings and their envelopes (with cost.py's figures), and the settings of the dearest moments
are written out as short vector files for the bench to measure.

    python tune_cost.py <dir for the vectors> [how many moments] [on]

on: the driver keeps on only the parts in use (driver.py); else every part is on.
Each file sets the core as the tune had it, holds every sounding note's key down for 8 samples (so its
envelopes move), then the keys as they were for 24 more. An envelope that was resting at its sustain
is moving here, so the bench's figure is at or a little above the tune's own.
"""
import sys

from fm3_model import FmSynth3, A_ENV, A_GEN, A_CH, A_OUT, NE
import song

BUDGET = 2083


def reckon(s):
    """About how many clocks a sample takes with these parts on, these settings and envelopes; and
    how many of its envelopes are moving."""
    r, n, moving = s.ram, 106, 0
    for kind, i in s.lst:
        if kind == 1:
            e = s.env[i]
            m = not (e.state == 'S' or (e.state == 'R' and e.env == 0))
            moving += m
            n += 6
        elif kind == 2:
            b = A_GEN + 8 * i
            ins = sum(1 for w in r[b + 4:b + 7] if w & 127)
            pl = sum(1 for w in r[b + 4:b + 7] if w & 127 and (w >> 7) & 3)      # inputs that move pitch or level
            n += 26 + (8 if (r[b] & 7) == 5 else 0) + (5 + 3 * ins + 12 * pl if ins else 0)
        elif kind == 3:
            b = A_CH + 8 * i
            d, f = (r[b] >> 4) & 15, r[b] & 1
            n += 17 + (72 if f else 0) + (4 if f and r[b + 5] & 127 else 0) + (66 if d else 0) - (10 if d and f else 0)
            n += 4 if r[b + 6] & 15 else 0
        else:
            n += 68 + (132 if (r[A_OUT + 1] >> 4) & 15 else 0) + 74 * bin(r[A_OUT + 2] & 3).count('1')
    return n, moving


def vectors(path, ram, wt, held, gate):
    """A vector file: the settings, the keys in `held` down for 8 samples, then `gate` for 24."""
    s = FmSynth3()
    s.dlen = 10
    out = []
    for t in range(16):
        for i in range(256):
            if wt[t][i]:
                s.write_wt(t, i, wt[t][i])
                out.append("1 %x %x" % (t << 8 | i, wt[t][i] & 0xFFFF))
    for a in range(0x400):
        if ram[a] != s.ram[a]:
            s.write(a, ram[a])
            out.append("0 %x %x" % (a, ram[a]))
    for g, k in ((held, 8), (gate, 24)):
        s.gate = g
        out.append("2 %x 0" % g)
        for _ in range(k):
            l, r = s.sample()
            out.append("3 %x %x" % (l & 0xFFFF, r & 0xFFFF))
    out.append("4 0 0")
    open(path, 'w').write('\n'.join(out) + '\n')


def main():
    switch = sys.argv[-1] == 'on' and bool(sys.argv.pop())
    d_, top = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3
    seen = []

    def each(s, d, t):
        if switch:                              # nothing that sounds may be off
            r, on = s.ram, set(s.lst)
            for i in range(32):
                b = A_GEN + 8 * i
                if r[b + 2] & 0xFF and (2, i) not in on:
                    assert (r[b + 3] >> 9) & 15 == 0 and not any(
                        (w & 127) == 1 + i for j in range(32) if (2, j) in on for w in r[A_GEN + 8 * j + 4:A_GEN + 8 * j + 7]), (t, i)
            for kind, i in s.lst:
                if kind == 2:
                    b = A_GEN + 8 * i
                    c = (r[b + 3] >> 9) & 15
                    assert (1, (r[b + 3] >> 4) & 31) in on or not r[b + 2] & 0xFF, (t, i, 'envelope')
                    assert c == 0 or (3, c - 1) in on, (t, i, 'channel')
                if kind == 3 and r[A_CH + 8 * i] & 2:
                    assert (4, 0) in on, (t, i, 'amp')
        n, moving = reckon(s)
        held = s.gate
        for kind, e in s.lst:                   # a note let go but still sounding: its key too
            if kind == 1 and s.env[e].env and not (s.ram[A_ENV + 2 * e + 1] >> 4) & 127:
                held |= 1 << (s.ram[A_ENV + 2 * e + 1] & 15)
        seen.append((n, t, moving, list(s.ram), held & 0x7FFF, s.gate, len(s.lst)))

    s = song.run(switch=switch, each=each)[0]
    costs = sorted(x[0] for x in seen)
    print("%s. %d blocks; reckoned: the dearest %d clocks, the middle one %d, %d blocks over %d"
          % ('the parts in use on' if switch else 'every part on', len(seen), costs[-1], costs[len(costs) // 2], sum(1 for c in costs if c > BUDGET), BUDGET))
    bars = {}
    for x in seen:                              # the dearest block of each bar, and of those the dearest few
        b = int(x[1] // song.BAR)
        if b not in bars or x[0] > bars[b][0]:
            bars[b] = x
    for b in sorted(bars):
        print("bar %2d  %5d clocks reckoned, %2d parts on, %2d envelopes moving" % (b + 1, bars[b][0], bars[b][6], bars[b][2]))
    for k, x in enumerate(sorted(bars.values(), key=lambda x: -x[0])[:top]):
        f = "%s/tune_%s_%d.txt" % (d_, 'on' if switch else 'all', k)
        vectors(f, x[3], s.wt, x[4], x[5])
        print("%s: %.3f s (bar %d), reckoned %d" % (f, x[1], x[1] // song.BAR + 1, x[0]))


if __name__ == '__main__':
    main()
