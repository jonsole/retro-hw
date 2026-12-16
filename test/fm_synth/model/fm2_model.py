"""The simpler design, to listen to: every voice is one line,

    four tone generators -> distortion -> the voice's own filter -> volume

and a tone generator has three possible jobs: be heard, bend another (FM), or move the filter.
It reuses the first model's parts (envelope, waveforms' tables, shaper, filter arithmetic); what
is new is the voice. Nothing here is in docs/spec/fm_synth.md yet.

Words of voice v, at v << 5 (16 bits each):
   0  VCTRL  2-0 ALG, 5-3 FB, 6 FILT (the voice goes through its filter), 7 RESTART,
             8 FMOD: generator 0 moves the filter. It is then not heard and bends nothing,
             9 AMP: the voice goes to the amp (below), not straight to the output
   1  FREQ low, 2 FREQ high (24 bits, as before)
   3  VOL    6-0 left, 14-8 right
   4+4o OPA  2-0 WAVE (0 sine, 1 saw, 2 triangle, 3 pulse, 4 noise, 5 wavetable, 6 steady: the
             envelope alone), 6-3 MULT, 7 SYNC, 8 RING, 9 FIXED: the generator runs at FREQ2,
             not at the note
   5+4o OPB  11-0 PW, 15-12 TABLE
   6+4o OPC  7-0 LEVEL, 15-8 DETUNE
   7+4o OPD  AR, DR, SL, RR
  20  VFX    3-2 SHAPE, 7-4 DRIVE (the voice's distortion, before its filter)
  21  FMIX   3-0 low-pass, 7-4 band-pass, 11-8 high-pass gains
  22  FCUT   10-0 the cutoff
  23  FRES   3-0 resonance, 15-8 FAMT (signed): how far generator 0 moves the cutoff
  24  FREQ2  a second, fixed frequency for the voice, 0.0458 Hz a step (to 3 kHz), times MULT
The output has two paths. Voices with AMP are mixed and go through "the amp": a distortion
and then two biquads whose coefficients software writes (a speaker cabinet, a tone control). The
others are mixed clean. The two are added, and a master volume follows.
  0x100 MVOL   7-0, 32 is a gain of 1
  0x110 MDIST  1-0 SHAPE, 7-4 DRIVE: the amp's distortion
  0x111 MCTRL  bit 0, bit 1: biquad 0, biquad 1 in use (else passed by);
               bit 2 BQ1FB: biquad 1 is in the feedback loop, not after biquad 0
  0x112 AMPVOL 7-0, 32 is a gain of 1: the amp's level into the mix
  0x113 FBAMT  7-0 signed: how much of the amp's output comes back into its input, of 128
  0x114 FBDLY  13-0: how long that takes, in samples (1 to 16,383: 0.02 ms to 0.34 s)
  0x120 + 10k  biquad k: b0, b1, b2, a1, a2, each 24 bits signed in 2.22 fixed point, low word
               then high:  y = b0 x + b1 x1 + b2 x2 - a1 y1 - a2 y2
"""
from fm_synth_model import (FS, SINE, ALG_MODS, Env, Filt, Shaper, sx, sat16)

STEADY = 6


class Biquad:
    """One programmable biquad, direct form 1. Its outputs are kept with 8 fraction bits, so a
    low or sharp setting does not stick or hum to itself."""
    def __init__(self):
        self.x1 = self.x2 = self.y1 = self.y2 = 0

    def run(self, x, c):
        xf = x << 8
        acc = c[0] * xf + c[1] * self.x1 + c[2] * self.x2 - c[3] * self.y1 - c[4] * self.y2
        y = max(-(1 << 31), min((1 << 31) - 1, (acc + (1 << 21)) >> 22))
        self.x2, self.x1, self.y2, self.y1 = self.x1, xf, self.y1, y
        return (y + 128) >> 8


class FmSynth2:
    def __init__(self, nv=8, os_=2):
        self.nv = nv
        self.os = os_
        self.ram = [0] * 512
        self.ram[0x100] = 32
        self.wt = [[0] * 256 for _ in range(16)]
        self.gate = 0
        self.gprev = 0
        self.P = [[0] * 4 for _ in range(nv)]
        self.y = [[0] * 4 for _ in range(nv)]
        self.wrap = [[0] * 4 for _ in range(nv)]
        self.msb = [[0] * 4 for _ in range(nv)]
        self.b19 = [[0] * 4 for _ in range(nv)]
        self.lfsr = [[0x7FFFFF] * 4 for _ in range(nv)]
        self.fb = [[0, 0] for _ in range(nv)]
        self.env = [[Env() for _ in range(4)] for _ in range(nv)]
        self.filt = [Filt() for _ in range(nv)]
        self.vshaper = [Shaper(os_) for _ in range(nv)]
        self.mshaper = [Shaper(os_), Shaper(os_)]
        self.bq = [[Biquad(), Biquad()], [Biquad(), Biquad()]]      # [biquad][left, right]
        self.ram[0x112] = 32
        self.dl = [[0] * 16384, [0] * 16384]                        # the feedback loop's delay, left and right
        self.dpos = 0
        self.dcx = [0, 0]
        self.dcy = [0, 0]
        self.peak = 0
        self.clipped = 0

    def write(self, addr, data):
        self.ram[addr] = data & 0xFFFF

    def write_wt(self, table, i, v):
        self.wt[table & 15][i & 255] = sx(v)

    def sample(self):
        r, gate = self.ram, self.gate
        L = R = AL = AR = 0
        for n in range(self.nv):
            b = n << 5
            vctrl = r[b]
            alg, fbv = vctrl & 7, (vctrl >> 3) & 7
            filt_on, restart, fmod, amp = (vctrl >> 6) & 1, (vctrl >> 7) & 1, (vctrl >> 8) & 1, (vctrl >> 9) & 1
            freq = r[b + 1] | ((r[b + 2] & 0xFF) << 16)
            freq2 = r[b + 24] << 4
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
                wave, mult, sync, ring, fixed = w0 & 7, (w0 >> 3) & 15, (w0 >> 7) & 1, (w0 >> 8) & 1, (w0 >> 9) & 1
                pw, tsel = r[b + 5 + 4 * o] & 0xFFF, r[b + 5 + 4 * o] >> 12
                level, det = r[b + 6 + 4 * o] & 0xFF, sx(r[b + 6 + 4 * o] >> 8, 8)
                od = r[b + 7 + 4 * o]
                f = (((freq2 if fixed else freq) * (1 if mult == 0 else 2 * mult)) >> 1) & 0xFFFFFF
                f = (f + ((f * det) >> 12)) & 0xFFFFFF
                pn = P[o] + f
                wr = pn >> 24
                pn &= 0xFFFFFF
                src = (o - 1) & 3
                if sync and wrap[src]:
                    pn = 0
                if o == 0:
                    m = ((self.fb[n][0] + self.fb[n][1]) >> (8 - fbv)) if fbv else 0
                else:                               # a generator that moves the filter bends nothing
                    m = sum(y[k] for k in mods.get(o, []) if not (fmod and k == 0))
                ph = ((pn >> 8) + (m << 2)) & 0xFFFF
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
                    if ((pn >> 19) & 1) and not b19[o]:
                        l = self.lfsr[n][o]
                        self.lfsr[n][o] = ((l << 1) | (((l >> 22) ^ (l >> 17)) & 1)) & 0x7FFFFF
                    w = sx(self.lfsr[n][o] >> 7)
                elif wave == 5:
                    t, i = self.wt[tsel], ph >> 8
                    w = t[i] + (((t[(i + 1) & 255] - t[i]) * (ph & 255)) >> 8)
                elif wave == STEADY:
                    w = 32767
                else:
                    q, idx = ph >> 14, (ph >> 4) & 1023
                    sv = SINE[1023 - idx if q & 1 else idx]
                    w = -sv if q & 2 else sv
                b19[o] = (pn >> 19) & 1
                P[o], wrap[o], msb[o] = pn, wr, (pn >> 23) & 1
                e = self.env[n][o].step(od & 15, (od >> 4) & 15, (od >> 8) & 15, (od >> 12) & 15)
                y[o] = (w * ((e * level) >> 8)) >> 16
            self.fb[n] = [y[0], self.fb[n][0]]
            v = sum(y[k] for k in carriers if not (fmod and k == 0))
            vfx = r[b + 20]
            v = self.vshaper[n](v, (vfx >> 4) & 15, (vfx >> 2) & 3)
            if filt_on:
                fres = r[b + 23]
                cut = (r[b + 22] & 0x7FF) + (((y[0] * sx(fres >> 8, 8)) >> 11) if fmod else 0)
                v = self.filt[n].run(v, max(0, min(2047, cut)), fres & 15, r[b + 21])
            if amp:
                AL += v * vl
                AR += v * vr
            else:
                L += v * vl
                R += v * vr
        self.gprev = gate
        # the amp: what came out a while ago is added to what goes in (the feedback loop), then
        # distortion, then the two biquads; biquad 1 can sit in the loop instead
        md, ms, mctrl = (r[0x110] >> 4) & 15, r[0x110] & 3, r[0x111]
        fbamt, fbdly = sx(r[0x113], 8), max(1, r[0x114] & 0x3FFF)
        bqc = [[sx(r[0x120 + 10 * k + 2 * i] | (r[0x121 + 10 * k + 2 * i] & 0xFF) << 16, 24) for i in range(5)] for k in (0, 1)]
        out = []
        for ch, a in ((0, AL >> 9), (1, AR >> 9)):
            back = self.dl[ch][(self.dpos - fbdly) & 16383] if fbamt else 0
            if (mctrl & 6) == 6:
                back = self.bq[1][ch].run(back, bqc[1])
            v = self.mshaper[ch](a + ((back * fbamt) >> 7), md, ms)
            if mctrl & 1:
                v = self.bq[0][ch].run(v, bqc[0])
            if (mctrl & 6) == 2:
                v = self.bq[1][ch].run(v, bqc[1])
            self.dl[ch][self.dpos] = max(-131072, min(131071, v))      # 18 bits: a block RAM's width, and no clipping at 16
            out.append(v)
        self.dpos = (self.dpos + 1) & 16383
        al, ar = out
        ampvol = r[0x112] & 0xFF
        xl, xr = (L >> 9) + ((al * ampvol) >> 5), (R >> 9) + ((ar * ampvol) >> 5)
        yl = xl - self.dcx[0] + ((self.dcy[0] * 1023 + 512) >> 10)
        yr = xr - self.dcx[1] + ((self.dcy[1] * 1023 + 512) >> 10)
        self.dcx, self.dcy = [xl, xr], [yl, yr]
        mvol = r[0x100] & 0xFF
        ol, orr = (yl * mvol) >> 5, (yr * mvol) >> 5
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
