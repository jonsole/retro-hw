"""What each part costs in clocks, measured on the core: a few settings at a time on top of every
part on and silent, and the longest sample each gives.

    python cost.py <bench .vvp> <dir for the vectors>

Run it from test/fm_synth (the core reads its hex files from there):
    python model/cost.py build/tb.vvp build
"""
import subprocess
import sys

from fm3_model import FmSynth3, A_NOTE, A_ENV, A_GEN, A_CH, A_OUT, A_ON, tap, G

CASES = [
    ("every part on, everything silent", []),
    ("every part off (the output alone)", [(A_ON + k, 0) for k in range(5)]),
    ("one envelope on", [(A_ON + k, k == 0) for k in range(5)]),
    ("one generator on", [(A_ON + k, k == 2) for k in range(5)]),
    ("one channel on", [(A_ON + k, k == 4) for k in range(5)]),
    ("the amp on", [(A_ON + k, 0x100 * (k == 4)) for k in range(5)]),
    ("one channel's filter", [(A_CH, 1), (A_CH + 3, 1200), (A_CH + 2, 0x00F)]),
    ("... its cutoff moved by a node", [(A_CH, 1), (A_CH + 3, 1200), (A_CH + 2, 0x00F), (A_CH + 4, 0x4000), (A_CH + 5, 33)]),
    ("one channel's distortion", [(A_CH, 6 << 4)]),
    ("one channel's distortion and filter", [(A_CH, 6 << 4 | 1), (A_CH + 3, 1200), (A_CH + 2, 0x00F)]),
    ("one channel's send", [(A_CH + 6, 2 | 64 << 8)]),
    ("one generator with a detune", [(A_GEN + 2, 3 << 8)]),
    ("one generator with one bend input", [(A_GEN + 4, tap(G(1), 0, 16))]),
    ("one generator with a pitch, a level and a times input",
     [(A_GEN + 4, tap(G(1), 1, 8)), (A_GEN + 5, tap(G(2), 2, 8)), (A_GEN + 6, tap(G(3), 3, 8))]),
    ("one wavetable generator", [(A_GEN, 5 | 1 << 3)]),
    ("32 envelopes in their attack (rate 0)", [('gate', 1)]),
    ("32 envelopes in their attack", [(A_ENV + 2 * e, 0x5F52) for e in range(32)] + [('gate', 1)]),
    ("32 envelopes in their decay", [(A_ENV + 2 * e, 0x505F) for e in range(32)] + [('gate', 1), ('run', 140)]),
    ("32 envelopes in their release", [(A_ENV + 2 * e, 0x5F52) for e in range(32)] + [('gate', 1), ('run', 3), ('gate', 0)]),
    ("the amp's distortion", [(A_OUT + 1, 6 << 4)]),
    ("the amp's first biquad", [(A_OUT + 2, 1)]),
    ("the amp's two biquads", [(A_OUT + 2, 3)]),
]


def main():
    vvp, d = sys.argv[1], sys.argv[2]
    base = None
    for name, sets in CASES:
        s = FmSynth3()
        s.dlen = 10
        s.write(A_OUT, 0)
        s.write(A_OUT + 3, 0)
        out = []
        for a, v in sets:
            if a == 'gate':
                s.gate = v
                out.append("2 %x 0" % v)
            elif a == 'run':
                for _ in range(v):
                    l, r = s.sample()
                    out.append("3 %x %x" % (l & 0xFFFF, r & 0xFFFF))
            else:
                s.write(a, v)
                out.append("0 %x %x" % (a, v))
        if not out:
            out.append("0 0 0")
        for _ in range(4):
            l, r = s.sample()
            out.append("3 %x %x" % (l & 0xFFFF, r & 0xFFFF))
        out.append("4 0 0")
        f = d + '/cost.txt'
        open(f, 'w').write('\n'.join(out) + '\n')
        t = subprocess.run(['vvp', '-n', vvp, '+vec=' + f], capture_output=True, text=True).stdout
        line = [x for x in t.split('\n') if 'samples,' in x][0]
        n = int(line.split('longest sample ')[1].split()[0])
        ok = ', 0 wrong' in line
        base = n if base is None else base
        print("%-58s %5d  %+5d%s" % (name, n, n - base, '' if ok else '   NOT AS THE MODEL'))


if __name__ == '__main__':
    main()
