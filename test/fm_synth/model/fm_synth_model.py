"""Listening model of fm_synth (docs/spec/fm_synth.md), for judging the sound.

Follows section 4 of the spec. Oscillators, envelopes, distortion, filters
and mix are integer arithmetic as the core will do it; the oversampling
filters are still floating point (S15), and the tables are the values chosen
here by formula (S2, S3, S4).

    s = FmSynth(nv=8)
    s.write(addr, data)              # a word of the settings (spec 2.3)
    s.gate = 0b101                   # voices' gates, any time
    left, right = s.render(n)        # n output samples, lists of ints
"""
import math
import operator

FS = 48000
RATE_T = 15  # rates 1..15


# ---------------------------------------------------------------- tables
# sine: a quarter wave of 1,024 entries, 15 bits, sampled at the middle of a step
SINE = [round(32767 * math.sin((i + 0.5) * math.pi / 2048)) for i in range(1024)]


def _attack_step(ar):
    """Per sample, in the envelope's 24 bits: AR 1 takes 8 s, each rate 1.8 times faster."""
    t = 8.0 / (1.8 ** (ar - 1))
    return max(1, round((1 << 24) / (t * FS)))


def _fall_coef(r):
    """Per sample, 24-bit fraction of the distance: time constant 3 s down to 3 ms."""
    tau = 3.0 / (1.64 ** (r - 1))
    return max(1, round((1 - math.exp(-1.0 / (tau * FS))) * (1 << 24)))


ATT = [0] + [_attack_step(r) for r in range(1, 16)]
FALL = [0] + [_fall_coef(r) for r in range(1, 16)]

ALG_MODS = {  # operator -> operators that modulate it, and the carriers
    0: ({1: [0], 2: [1], 3: [2]}, [3]),
    1: ({2: [0, 1], 3: [2]}, [3]),
    2: ({2: [1], 3: [0, 2]}, [3]),
    3: ({1: [0], 3: [1, 2]}, [3]),
    4: ({1: [0], 3: [2]}, [1, 3]),
    5: ({1: [0], 2: [0], 3: [0]}, [1, 2, 3]),
    6: ({1: [0]}, [1, 2, 3]),
    7: ({}, [0, 1, 2, 3]),
}


def cutoff_hz(cut):
    return 30.0 * (12000.0 / 30.0) ** (cut / 2047.0)


def res_k(res):
    return 2.0 * 0.5 ** (res / 3.0)


def sx(v, bits=16):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


def sat16(v):
    return max(-32768, min(32767, v))


# distortion: drive gain 2^(d/3) in 8.8 for d = 1..15 (d = 0 is off); a tanh table of
# 257 points over 0 to 4 full scales, interpolated
GAIN = [256] + [round(256 * 2 ** (d / 3)) for d in range(1, 16)]
TANH = [round(32767 * math.tanh(i / 64)) for i in range(257)]
SOFT, HARD, FOLD, ASYM = 0, 1, 2, 3


def shape(x, kind):
    """x: signed, already driven. Result 16 bits signed."""
    if kind == HARD:
        return sat16(x)
    if kind == FOLD:
        u = (x + 32768) & 0x1FFFF
        if u >= 65536:
            u = 131071 - u
        return u - 32768
    if kind == ASYM and x < 0:          # the negative half hard-clips at half height
        return max(x, -16384)
    ax = abs(x)
    i = ax >> 9
    if i >= 256:
        y = TANH[256]
    else:
        y = TANH[i] + (((TANH[i + 1] - TANH[i]) * (ax & 511)) >> 9)
    return -y if x < 0 else y


def drive(x, d, kind, hi=0):
    """hi: the gain is 8 times more."""
    return x if d == 0 else shape((x * GAIN[d] * (8 if hi else 1)) >> 8, kind)


# ---------------------------------------------------------------- oversampling
def _i0(x):
    t, k = 1.0, 1
    sm = 1.0
    while t > 1e-12:
        t *= (x / (2 * k)) ** 2
        sm += t
        k += 1
    return sm


def kaiser_lp(fc, n, beta):
    """A lowpass of n taps (odd), cutoff fc as a fraction of the rate it runs at, DC gain 1."""
    m = (n - 1) / 2
    h = []
    for i in range(n):
        t = i - m
        sinc = 2 * fc if t == 0 else math.sin(2 * math.pi * fc * t) / (math.pi * t)
        r = (i - m) / m
        h.append(sinc * _i0(beta * math.sqrt(max(0.0, 1 - r * r))) / _i0(beta))
    sm = sum(h)
    return [v / sm for v in h]


# Both are half-band filters (cutoff a quarter of their rate, every second tap 0): stage 1 runs at
# 96 kHz and passes to 20.5 kHz, stops from 27.5 kHz; stage 2 runs at 192 kHz, passes to 20.5 kHz,
# stops from 75.5 kHz (what would fold back into the audible band)
H1 = kaiser_lp(0.25, 59, 6.8)
H2 = kaiser_lp(0.25, 15, 6.8)
HALF = (H1, H2)


def half_int(h):
    """A half-band filter's taps as the core keeps them: the even ones, as 18-bit signed numbers of
    2^18, the nearest to the middle nudged so that they come to a half exactly. The middle tap is a
    half and the other odd ones are 0, and are not kept."""
    e = h[0::2]
    m = len(e) // 2
    q = [round(v * (1 << 18)) for v in e[:m]]
    q[m - 1] += (1 << 16) - sum(q)
    return q + q[::-1]


C1 = half_int(H1)             # 30 taps, 15 different
C2 = half_int(H2)             # 8 taps, 4 different


class Up2:
    """One sample in, two out, at twice the rate: in whole numbers."""
    def __init__(self, c):
        self.c = c
        self.hist = [0] * len(c)

    def push(self, x):
        self.hist.insert(0, x)
        self.hist.pop()
        return ((sum(map(operator.mul, self.c, self.hist)) + (1 << 16)) >> 17,
                self.hist[len(self.c) // 2 - 1])


class Dn2:
    """Two samples in, one out, at half the rate: in whole numbers."""
    def __init__(self, c):
        self.c = c
        self.n = 2 * len(c) - 1
        self.hist = [0] * self.n

    def push(self, a, b):
        self.hist.insert(0, a)
        self.hist.insert(0, b)
        del self.hist[self.n:]
        return (sum(map(operator.mul, self.c, self.hist[0::2])) + (self.hist[self.n // 2] << 17) + (1 << 17)) >> 18


class Shaper:
    """The distortion, at os_ times the rate (1, 2 or 4), in whole numbers (spec 4.6).

    Oversampled, the result is NOT saturated to 16 bits: a band-limited clipped wave overshoots
    full scale by up to about a tenth, and clipping that at the base rate aliases all over again
    (it cost 20 dB when tried). The result is up to 17 bits; the sums it goes into are wide."""
    def __init__(self, os_=1):
        self.os = os_
        if os_ >= 2:
            self.u1, self.d1 = Up2(C1), Dn2(C1)
        if os_ >= 4:
            self.u2 = [Up2(C2), Up2(C2)]
            self.d2 = [Dn2(C2), Dn2(C2)]

    def __call__(self, x, d, kind, hi=0):
        if d == 0:
            return x
        g = GAIN[d] * (8 if hi else 1)
        if self.os == 1:
            return shape((x * g) >> 8, kind)
        a, b = self.u1.push(x)
        if self.os == 2:
            return self.d1.push(shape((a * g) >> 8, kind), shape((b * g) >> 8, kind))
        out = []
        for k, v in enumerate((a, b)):
            p, q = self.u2[k].push(v)
            out.append(self.d2[k].push(shape((p * g) >> 8, kind), shape((q * g) >> 8, kind)))
        return self.d1.push(out[0], out[1])


class Up2F:
    def __init__(self, h):
        self.he, self.ho = [2 * v for v in h[0::2]], [2 * v for v in h[1::2]]
        self.hist = [0.0] * len(self.he)

    def push(self, x):
        self.hist.insert(0, x)
        self.hist.pop()
        return (sum(map(operator.mul, self.he, self.hist)),
                sum(map(operator.mul, self.ho, self.hist[:len(self.ho)])))


class Dn2F:
    def __init__(self, h):
        self.h = h
        self.hist = [0.0] * len(h)

    def push(self, a, b):
        self.hist.insert(0, a)
        self.hist.insert(0, b)
        del self.hist[len(self.h):]
        return sum(map(operator.mul, self.h, self.hist))


class ShaperF:
    """The distortion as it was first heard, its two filters in floating point: to compare with.

    Oversampled, the result is NOT saturated to 16 bits: a band-limited clipped wave overshoots
    full scale by up to about a tenth, and clipping that at the base rate aliases all over again
    (it cost 20 dB when tried). The result is up to 17 bits; the sums it goes into are wide."""
    def __init__(self, os_=1):
        self.os = os_
        if os_ >= 2:
            self.u1, self.d1 = Up2F(H1), Dn2F(H1)
        if os_ >= 4:
            self.u2 = [Up2F(H2), Up2F(H2)]
            self.d2 = [Dn2F(H2), Dn2F(H2)]

    def __call__(self, x, d, kind, hi=0):
        if d == 0:
            return x
        g = GAIN[d] * (8 if hi else 1) / 256.0
        if self.os == 1:
            return shape(int(x * g), kind)
        a, b = self.u1.push(x)
        if self.os == 2:
            return round(self.d1.push(shape(int(a * g), kind), shape(int(b * g), kind)))
        out = []
        for k, v in enumerate((a, b)):
            p, q = self.u2[k].push(v)
            out.append(self.d2[k].push(shape(int(p * g), kind), shape(int(q * g), kind)))
        return round(self.d1.push(out[0], out[1]))


class Crush:
    """Bit-crusher: drops `bits` low bits and holds a sample for `hold` more samples."""
    def __init__(self):
        self.cnt = 0
        self.held = 0

    def __call__(self, x, bits, hold):
        if self.cnt == 0:
            self.held = x
            self.cnt = hold
        else:
            self.cnt -= 1
        y = self.held
        if bits:
            y = ((y + (1 << (bits - 1))) >> bits) << bits
        return y


# ---------------------------------------------------------------- envelope
class Env:
    def __init__(self):
        self.env = 0          # 24 bits, the top 16 are the level
        self.state = 'R'      # A, D, S, R

    def gate_edge(self, rose):
        self.state = 'A' if rose else 'R'

    def step(self, ar, dr, sl, rr):
        e = self.env
        if self.state == 'A':
            if ar:
                e += ATT[ar]
                if e >= (1 << 24) - 1:
                    e = (1 << 24) - 1
                    self.state = 'D'
        elif self.state == 'D':
            tgt = (sl * 4369) << 8
            if dr and e > tgt:
                e -= max(1, ((e - tgt) * FALL[dr]) >> 24)
                if e <= tgt:
                    e = tgt
                    self.state = 'S'
            elif e <= tgt:
                self.state = 'S'
        elif self.state == 'R':
            if rr and e:
                e -= max(1, (e * FALL[rr]) >> 24)
        self.env = e
        return e >> 8


# ---------------------------------------------------------------- a filter
# The filter's tables (spec 4.8). g is tan(pi fc / 48000) in 0.24 fixed point, for a cutoff that
# rises exponentially from 30 Hz to 12 kHz; k is 2 x 0.5^(RES/3) in 2.14. With g in 0.17 the
# lowest cutoffs were 35 dB from the floating-point filter: g is 0.002 there and g x g is lost.
GTAB = [min((1 << 24) - 1, round(math.tan(math.pi * cutoff_hz(c) / FS) * (1 << 24))) for c in range(2048)]
KTAB = [round(res_k(r) * (1 << 14)) for r in range(16)]
FRAC = 8                      # fraction bits of the filter's state
SMAX = (1 << 31) - 1          # its state saturates at 32 bits: 24 whole, 8 fraction


def sat32(v):
    return max(-SMAX - 1, min(SMAX, v))


class Filt:
    """One trapezoidal state variable filter with its envelope (spec 4.8), in integers."""
    def __init__(self):
        self.env = Env()
        self.gprev = 0
        self.ic1 = 0
        self.ic2 = 0

    def step(self, w, x, gate):
        fm, fcut, fres, fenv_w, fgate = w[0], w[1] & 0x7FF, w[2], w[3], w[4]
        now = 1 if (gate & fgate) else 0
        if now and not self.gprev:
            self.env.gate_edge(True)
        elif self.gprev and not now:
            self.env.gate_edge(False)
        self.gprev = now
        fe = self.env.step(fenv_w & 15, (fenv_w >> 4) & 15, (fenv_w >> 8) & 15, (fenv_w >> 12) & 15)
        cut = max(0, min(2047, fcut + ((fe * sx(fres >> 8, 8)) >> 12)))
        return self.run(x, cut, fres & 15, fm)

    def run(self, x, cut, res, fm):
        """The filter alone: one sample in, with this cutoff (0 to 2047), resonance and mix."""
        g, k = GTAB[cut], KTAB[res]
        d = (1 << 24) + ((g * (g + (k << 10))) >> 24)       # 1 + g(g + k), 3.24
        a1 = ((1 << 48) + (d >> 1)) // d                    # 0.24
        a2 = (g * a1 + (1 << 23)) >> 24
        xf = x << FRAC
        v3 = xf - self.ic2
        v1 = (a1 * self.ic1 + a2 * v3 + (1 << 23)) >> 24    # band-pass
        v2 = self.ic2 + ((g * v1 + (1 << 23)) >> 24)        # low-pass
        self.ic1 = sat32(2 * v1 - self.ic1)
        self.ic2 = sat32(2 * v2 - self.ic2)
        hp = xf - ((k * v1 + (1 << 13)) >> 14) - v2
        m = (fm & 15) * v2 + ((fm >> 4) & 15) * v1 + ((fm >> 8) & 15) * hp
        return sat16((m + (1 << (3 + FRAC))) >> (4 + FRAC))


class FiltRef:
    """The same filter in floating point: the reference the integer one is measured against."""
    def __init__(self):
        self.env = Env()
        self.gprev = 0
        self.ic1 = 0.0
        self.ic2 = 0.0

    def step(self, w, x, gate):
        fm, fcut, fres, fenv_w, fgate = w[0], w[1] & 0x7FF, w[2], w[3], w[4]
        now = 1 if (gate & fgate) else 0
        if now and not self.gprev:
            self.env.gate_edge(True)
        elif self.gprev and not now:
            self.env.gate_edge(False)
        self.gprev = now
        fe = self.env.step(fenv_w & 15, (fenv_w >> 4) & 15, (fenv_w >> 8) & 15, (fenv_w >> 12) & 15)
        cut = max(0, min(2047, fcut + ((fe * sx(fres >> 8, 8)) >> 12)))
        g = math.tan(math.pi * cutoff_hz(cut) / FS)
        k = res_k(fres & 15)
        a1 = 1.0 / (1.0 + g * (g + k))
        a2 = g * a1
        a3 = g * a2
        v3 = x - self.ic2
        v1 = a1 * self.ic1 + a2 * v3
        v2 = self.ic2 + a2 * self.ic1 + a3 * v3
        self.ic1 = 2 * v1 - self.ic1
        self.ic2 = 2 * v2 - self.ic2
        hp = x - k * v1 - v2
        return max(-32768.0, min(32767.0, ((fm & 15) * v2 + ((fm >> 4) & 15) * v1 + ((fm >> 8) & 15) * hp) / 16))


# ---------------------------------------------------------------- the synth
class FmSynth:
    def __init__(self, nv=8, os_=1):
        self.nv = nv
        self.os = os_
        self.vshaper = [Shaper(os_) for _ in range(nv)]
        self.vcrush = [Crush() for _ in range(nv)]
        self.mshaper = [Shaper(os_), Shaper(os_)]
        self.mcrush = [Crush(), Crush()]
        self.ishaper = Shaper(os_)
        self.ram = [0] * 512
        self.wt = [[0] * 256 for _ in range(16)]     # the wavetables: 16 of one cycle, 256 samples
        self.gate = 0
        self.P = [[0] * 4 for _ in range(nv)]
        self.y = [[0] * 4 for _ in range(nv)]
        self.wrap = [[0] * 4 for _ in range(nv)]
        self.msb = [[0] * 4 for _ in range(nv)]
        self.b19 = [[0] * 4 for _ in range(nv)]
        self.lfsr = [[0x7FFFFF] * 4 for _ in range(nv)]
        self.fb = [[0, 0] for _ in range(nv)]
        self.env = [[Env() for _ in range(4)] for _ in range(nv)]
        self.gprev = 0
        self.filt = [Filt(), Filt()]
        self.dcx = [0, 0]
        self.dcy = [0, 0]
        self.peak = 0
        self.clipped = 0

    def write(self, addr, data):
        self.ram[addr] = data & 0xFFFF

    def write_wt(self, table, i, v):
        self.wt[table & 15][i & 255] = sx(v)

    def sample(self):
        r = self.ram
        gate = self.gate
        L = R = 0
        fsum = [0, 0]
        for n in range(self.nv):
            b = n << 5
            vctrl = r[b]
            alg, fbv, restart = vctrl & 7, (vctrl >> 3) & 7, (vctrl >> 7) & 1
            vfx = r[b + 20]
            route, vshape, vdrive, vhi = vfx & 3, (vfx >> 2) & 3, (vfx >> 4) & 15, (vfx >> 8) & 1
            freq = r[b + 1] | ((r[b + 2] & 0xFF) << 16)
            vl, vr = min(r[b + 3] & 0x7F, 64), min((r[b + 3] >> 8) & 0x7F, 64)
            g_now, g_old = (gate >> n) & 1, (self.gprev >> n) & 1
            rose, fell = g_now and not g_old, g_old and not g_now
            P, y, wrap, msb, b19 = self.P[n], self.y[n], self.wrap[n], self.msb[n], self.b19[n]
            mods, carriers = ALG_MODS[alg]
            for o in range(4):
                if rose:
                    self.env[n][o].gate_edge(True)
                    if restart:
                        P[o] = 0
                elif fell:
                    self.env[n][o].gate_edge(False)
            for o in range(4):
                w0 = r[b + 4 + 4 * o]
                wave, mult, sync, ring = w0 & 7, (w0 >> 3) & 15, (w0 >> 7) & 1, (w0 >> 8) & 1
                pw = r[b + 5 + 4 * o] & 0xFFF
                tsel = r[b + 5 + 4 * o] >> 12
                level = r[b + 6 + 4 * o] & 0xFF
                det = sx(r[b + 6 + 4 * o] >> 8, 8)
                od = r[b + 7 + 4 * o]
                f = ((freq * (1 if mult == 0 else 2 * mult)) >> 1) & 0xFFFFFF
                f = (f + ((f * det) >> 12)) & 0xFFFFFF
                pn = P[o] + f
                wr = pn >> 24
                pn &= 0xFFFFFF
                src = (o - 1) & 3
                if sync and wrap[src]:
                    pn = 0
                # modulation
                if o == 0:
                    if fbv:
                        m = (self.fb[n][0] + self.fb[n][1]) >> (8 - fbv)
                    else:
                        m = 0
                else:
                    m = sum(y[k] for k in mods.get(o, []))
                ph = ((pn >> 8) + (m << 2)) & 0xFFFF
                # waveform
                if wave == 1:
                    w = ph - 32768
                elif wave == 2:
                    t = (ph & 0x7FFF) << 1
                    w = (65535 - t if ph & 0x8000 else t) - 32768
                    if ring and msb[src]:
                        w = -w - 1
                elif wave == 3:
                    w = 32767 if (ph >> 4) < pw else -32768
                elif wave == 4:
                    bit19 = (pn >> 19) & 1
                    if bit19 and not b19[o]:
                        l = self.lfsr[n][o]
                        l = ((l << 1) | (((l >> 22) ^ (l >> 17)) & 1)) & 0x7FFFFF
                        self.lfsr[n][o] = l
                    w = sx(self.lfsr[n][o] >> 7)
                elif wave == 5:                     # a wavetable, interpolated between its samples
                    t, i = self.wt[tsel], ph >> 8
                    w = t[i] + (((t[(i + 1) & 255] - t[i]) * (ph & 255)) >> 8)
                else:
                    q, idx = ph >> 14, (ph >> 4) & 1023
                    s = SINE[1023 - idx if q & 1 else idx]
                    w = -s if q & 2 else s
                b19[o] = (pn >> 19) & 1
                P[o], wrap[o], msb[o] = pn, wr, (pn >> 23) & 1
                e = self.env[n][o].step(od & 15, (od >> 4) & 15, (od >> 8) & 15, (od >> 12) & 15)
                if o == 3:
                    e3 = e
                g = (e * level) >> 8
                y[o] = (w * g) >> 16
            self.fb[n] = [y[0], self.fb[n][0]]
            damt = sx(r[b + 22] & 0xFF, 8)
            deff = max(0, min(15, vdrive + ((damt * (e3 >> 8)) >> 11)))
            v = self.vshaper[n](sum(y[k] for k in carriers), deff, vshape, vhi)
            vc = r[b + 21]
            if vc & 0xFF:
                v = self.vcrush[n](v, vc & 15, (vc >> 4) & 15)
            if route == 0:
                L += v * vl
                R += v * vr
            else:
                if route & 1:
                    fsum[0] += v
                if route & 2:
                    fsum[1] += v
        self.gprev = gate
        # the two filters; with SERIES, A's output goes into B and not to the mix
        series = r[0x108 + 6] & 1
        wa = [r[0x100 + i] for i in range(6)]
        wb = [r[0x108 + i] for i in range(6)]
        ya = self.filt[0].step(wa, fsum[0], gate)
        if series:
            fcfg = r[0x108 + 6]
            fsum[1] += self.ishaper(ya, (fcfg >> 4) & 15, (fcfg >> 1) & 3, (fcfg >> 8) & 1)
        else:
            L += ya * min(wa[5] & 0x7F, 64)
            R += ya * min((wa[5] >> 8) & 0x7F, 64)
        yb = self.filt[1].step(wb, fsum[1], gate)
        L += yb * min(wb[5] & 0x7F, 64)
        R += yb * min((wb[5] >> 8) & 0x7F, 64)
        mdist = r[0x110]
        ms, md, mhi = mdist & 3, (mdist >> 4) & 15, (mdist >> 8) & 1
        # the DC blocker on the mix: y = x - x1 + y1 * 1023/1024 (rounded), a high-pass of 7.6 Hz;
        # then the output's distortion, which has the last word
        xl, xr = L >> 9, R >> 9
        yl = xl - self.dcx[0] + ((self.dcy[0] * 1023 + 512) >> 10)
        yr = xr - self.dcx[1] + ((self.dcy[1] * 1023 + 512) >> 10)
        self.dcx, self.dcy = [xl, xr], [yl, yr]
        ol, orr = self.mshaper[0](yl, md, ms, mhi), self.mshaper[1](yr, md, ms, mhi)
        if md and self.os > 1:          # headroom for the overshoot, so the output's saturation is not reached
            ol, orr = (ol * 7) >> 3, (orr * 7) >> 3
        mc = r[0x111]
        if mc & 0xFF:
            ol, orr = self.mcrush[0](ol, mc & 15, (mc >> 4) & 15), self.mcrush[1](orr, mc & 15, (mc >> 4) & 15)
        if abs(ol) > 32767 or abs(orr) > 32767:
            self.clipped += 1
        self.peak = max(self.peak, abs(ol), abs(orr))
        return sat16(ol), sat16(orr)

    def render(self, n):
        ls, rs = [], []
        for _ in range(n):
            a, b = self.sample()
            ls.append(a)
            rs.append(b)
        return ls, rs
