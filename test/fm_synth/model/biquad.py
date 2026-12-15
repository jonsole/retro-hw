"""What software does for the output's two biquads: five coefficients from a shape.

The usual formulas (R. Bristow-Johnson's "Audio EQ Cookbook"), scaled to the core's 2.22 fixed
point. A biquad is  y = b0 x + b1 x1 + b2 x2 - a1 y1 - a2 y2.

    load(synth, 0, lowpass(4000, 0.8))       # biquad 0; also switches it on
"""
import math

FS = 48000
ONE = 1 << 22


def _norm(b0, b1, b2, a0, a1, a2):
    return [round(v / a0 * ONE) for v in (b0, b1, b2, a1, a2)]


def _wa(f, q):
    w = 2 * math.pi * f / FS
    return math.cos(w), math.sin(w) / (2 * q)


def lowpass(f, q=0.707):
    c, al = _wa(f, q)
    return _norm((1 - c) / 2, 1 - c, (1 - c) / 2, 1 + al, -2 * c, 1 - al)


def highpass(f, q=0.707):
    c, al = _wa(f, q)
    return _norm((1 + c) / 2, -(1 + c), (1 + c) / 2, 1 + al, -2 * c, 1 - al)


def peaking(f, q, gain_db):
    c, al = _wa(f, q)
    a = 10 ** (gain_db / 40)
    return _norm(1 + al * a, -2 * c, 1 - al * a, 1 + al / a, -2 * c, 1 - al / a)


def lowshelf(f, gain_db, q=0.707):
    c, al = _wa(f, q)
    a = 10 ** (gain_db / 40)
    r = 2 * math.sqrt(a) * al
    return _norm(a * ((a + 1) - (a - 1) * c + r), 2 * a * ((a - 1) - (a + 1) * c), a * ((a + 1) - (a - 1) * c - r),
                 (a + 1) + (a - 1) * c + r, -2 * ((a - 1) + (a + 1) * c), (a + 1) + (a - 1) * c - r)


def highshelf(f, gain_db, q=0.707):
    c, al = _wa(f, q)
    a = 10 ** (gain_db / 40)
    r = 2 * math.sqrt(a) * al
    return _norm(a * ((a + 1) + (a - 1) * c + r), -2 * a * ((a - 1) + (a + 1) * c), a * ((a + 1) + (a - 1) * c - r),
                 (a + 1) - (a - 1) * c + r, 2 * ((a - 1) - (a + 1) * c), (a + 1) - (a - 1) * c - r)


def load(s, k, coefs):
    """Biquad k (0 or 1): ten words at 0x120 + 10k, each coefficient low word then high; then on."""
    for i, c in enumerate(coefs):
        s.write(0x120 + 10 * k + 2 * i, c & 0xFFFF)
        s.write(0x120 + 10 * k + 2 * i + 1, (c >> 16) & 0xFF)
    s.write(0x111, s.ram[0x111] | 1 << k)
