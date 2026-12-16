"""The bank design, to listen to: no voice is built in. There are four banks, and every connection
is a number that says "use that one":

  notes       16   a pitch and a key-down (the gate input's bit)
  envelopes   32   attack, decay, sustain, release; each picks the note whose key starts it, or a
                   node that does
  generators  32   a wave, a level, a pitch multiple; each picks its note (for pitch), its envelope,
                   the channel it is heard in, and three inputs: a node each, and whether it bends the
                   wave, moves the pitch or moves the level
  channels     8   distortion -> filter -> volume; each picks the node that moves its cutoff,
                   and goes to the amp, to the clean path, or into another channel

A node is anything with an output, and any input can name any node (7 bits):
  0 none, 1-32 a generator, 33-64 an envelope, 65-72 a channel (after its filter), 73 the amp
The nodes are worked in that order every sample. An input that names a node worked earlier gets this
sample's value; one worked later (or itself), the sample before's.

The parts are fm2_model.py's: waves, envelope, distortion, filter, the amp with its biquads and
feedback loop. Fm2OnBanks at the end runs an fm2 patch on the banks.

Words (16 bits each):
  notes       0x000 + 2n   FREQ low; FREQ high (7-0)
  envelopes   0x040 + 2e   3-0 AR, 7-4 DR, 11-8 SL, 15-12 RR;  then  3-0 NOTE, 10-4 GSRC (0: the
                           note's key; else a node: the key is down while it is above 0)
  generators  0x100 + 8i   0: 2-0 WAVE (0 sine, 1 saw, 2 triangle, 3 pulse, 4 noise, 5 wavetable,
                              6 steady), 6-3 MULT, 7 SYNC, 8 RING (both from generator i - 1),
                              9 RESTART (phase to 0 when its envelope's key goes down),
                              12-10 FB (this one bending itself)
                           1: 11-0 PW, 15-12 TABLE
                           2: 7-0 LEVEL, 15-8 DETUNE
                           3: 3-0 NOTE, 8-4 ENV, 12-9 DEST (0 not heard, 1 to 8 a channel)
                           4, 5, 6: inputs A, B and C: 6-0 SRC (a node), 8-7 WHAT (0 bend, 1 pitch,
                              2 level about full, 3 level times), 15-9 AMT (signed, of 32)
  channels    0x200 + 8c   0: 0 FILT, 1 AMP, 3-2 SHAPE, 7-4 DRIVE, 11-8 NEXT (0 to the mix, 1 to 8
                              into that channel instead)
                           1: 6-0 left volume, 14-8 right
                           2: FMIX (3-0 low, 7-4 band, 11-8 high)
                           3: FCUT
                           4: 3-0 RES, 15-8 FAMT
                           5: 6-0 FSRC (the node that moves the cutoff)
                           6: 3-0 SEND (0 none, 1 to 8: this channel's output also goes into that
                              channel, itself included), 15-8 SAMT (signed, of 128): how much
  output      0x280 MVOL, 0x281 MDIST, 0x282 MCTRL, 0x283 AMPVOL, 0x284 FBAMT, 0x285 FBDLY,
              0x286 FBSRC (6-0: the node that scales the feedback),
              0x290 + 10k biquad k        (as fm2_model.py's 0x100 to 0x114 and 0x120)
  on          0x300, 0x301 the envelopes that are worked, a bit each (envelope e is bit e of the
              two together); 0x302, 0x303 the generators; 0x304 bits 7-0 the channels, bit 8 the amp.
              One that is off takes no time in the core, and keeps what it has; what is sent to a
              channel or to the amp that is off is lost. All on to begin with

A channel fed by a lower-numbered channel gets this sample's output; by a higher-numbered one, the
sample before's.
"""
from fm_synth_model import FS, SINE, ALG_MODS, Env, Filt, Shaper, sx, sat16
from fm2_model import Biquad

NN, NE, NG, NC = 16, 32, 32, 8
A_NOTE, A_ENV, A_GEN, A_CH, A_OUT, A_ON = 0x000, 0x040, 0x100, 0x200, 0x280, 0x300
NOISE_SEED = [((i + 1) * 0x9E3779B1 >> 9) & 0x7FFFFF or 1 for i in range(NG)]
BEND, PITCH, LEVEL, TIMES = 0, 1, 2, 3          # what a generator's input does
AMP = 73                                        # the amp's node


def G(i):
    """The node of generator i (from 0)."""
    return 1 + i


def E(e):
    """The node of envelope e (from 0)."""
    return 33 + e


def C(c):
    """The node of channel c (1 to 8)."""
    return 64 + c


def tap(src, what=BEND, amt=32):
    """A generator's input word."""
    return src | what << 7 | (amt & 0x7F) << 9


class FmSynth3:
    def __init__(self, ng=NG, nc=NC, os_=2):
        """ng, nc: how many generators and channels to work (the rest are left out, to save time)."""
        self.ng, self.nc, self.os = ng, nc, os_
        self.fast = False          # True: a generator at LEVEL 0 is skipped, phase and all (the core would
                                   # still step it). Only to render long demos sooner
        self.ram = [0] * 0x400
        self.ram[A_OUT] = 32
        self.ram[A_OUT + 3] = 32
        self.wt = [[0] * 256 for _ in range(16)]
        self.gate = 0
        self.gprev = 0
        self.P = [0] * NG
        self.y = [0] * NG
        self.nd = [0] * 128        # the nodes' outputs, by their numbers
        self.egate = [0] * NE
        self.fb1 = [0] * NG
        self.fb2 = [0] * NG
        self.wrap = [0] * NG
        self.msb = [0] * NG
        self.b19 = [0] * NG
        # each generator's noise starts somewhere else in the sequence: no two alike, and none in the
        # run of ones the register would start with (23 steps before it looks random)
        self.lfsr = [NOISE_SEED[i] for i in range(NG)]
        self.env = [Env() for _ in range(NE)]
        self.ev = [0] * NE
        self.filt = [Filt() for _ in range(NC)]
        self.cshaper = [Shaper(os_) for _ in range(NC)]
        self.cin = [0] * NC
        self.mshaper = [Shaper(os_), Shaper(os_)]
        self.bq = [[Biquad(), Biquad()], [Biquad(), Biquad()]]
        self.dlen = 14             # the delay is 2^dlen samples (the core's DLEN)
        self.dlmem = False         # True: the delay as DLMEM keeps it, in 16-bit words of the machine's memory,
                                   # up to 65,535 samples long
        self.dl = [[0] * 65536, [0] * 65536]
        self.dpos = 0
        self.dcx = [0, 0]
        self.fberr = [0, 0]
        self.dcy = [0, 0]
        self.peak = 0
        self.clipped = 0
        self.gsum = [0] * NC       # what the generators have put in each channel
        self.L = self.R = self.AL = self.AR = 0
        self.av = [0, 0]           # the amp's output by its volume
        self.erose = [0] * NE
        # The parts that are on: there when the core is configured, all of them
        for k, v in enumerate((0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0x01FF)):
            self.ram[A_ON + k] = v
        self._parts()

    def write(self, addr, data):
        self.ram[addr] = data & 0xFFFF
        if A_ON <= addr < A_ON + 5:
            self._parts()

    def _parts(self):
        """The parts worked each sample, as (kind, which): 1 an envelope, 2 a generator, 3 a channel,
        4 the amp. Those that are on, in that order and by their numbers."""
        r = self.ram
        e, g, c = r[A_ON] | r[A_ON + 1] << 16, r[A_ON + 2] | r[A_ON + 3] << 16, r[A_ON + 4]
        self.lst = [(1, i) for i in range(NE) if e >> i & 1] + [(2, i) for i in range(self.ng) if g >> i & 1] \
            + [(3, i) for i in range(self.nc) if c >> i & 1] + ([(4, 0)] if c >> 8 & 1 else [])

    def write_wt(self, table, i, v):
        self.wt[table & 15][i & 255] = sx(v)

    def sample(self):
        """One output sample: the parts that are on, and then the output."""
        self.con = self.ram[A_ON + 4]       # the channels that are on (bit 8: the amp), as the sample starts
        self.erose = [0] * NE
        for kind, i in self.lst:
            (self._env, self._gen, self._chan, self._amp)[kind - 1](i)
        return self._out()

    def _env(self, e):
        r, gate = self.ram, self.gate
        ev, nd, erose = self.ev, self.nd, self.erose
        if True:
            od, w1 = r[A_ENV + 2 * e], r[A_ENV + 2 * e + 1]
            gs = (w1 >> 4) & 127
            g = (1 if nd[gs] > 0 else 0) if gs else (gate >> (w1 & 15)) & 1
            if g and not self.egate[e]:
                self.env[e].gate_edge(True)
                erose[e] = 1
            elif self.egate[e] and not g:
                self.env[e].gate_edge(False)
            self.egate[e] = g
            ev[e] = self.env[e].step(od & 15, (od >> 4) & 15, (od >> 8) & 15, (od >> 12) & 15)
            nd[33 + e] = ev[e] >> 1

    def _gen(self, i):
        r, nd, ev, erose, gsum = self.ram, self.nd, self.ev, self.erose, self.gsum
        P, y, wrap, msb, b19 = self.P, self.y, self.wrap, self.msb, self.b19
        if True:
            b = A_GEN + 8 * i
            w0 = r[b]
            wave, mult, sync, ring, restart = w0 & 7, (w0 >> 3) & 15, (w0 >> 7) & 1, (w0 >> 8) & 1, (w0 >> 9) & 1
            pw, tsel = r[b + 1] & 0xFFF, r[b + 1] >> 12
            level, det = r[b + 2] & 0xFF, sx(r[b + 2] >> 8, 8)
            if self.fast and level == 0:
                y[i] = nd[1 + i] = 0
                return
            gd, fbv = r[b + 3], (w0 >> 10) & 7
            note, e, dest = gd & 15, (gd >> 4) & 31, (gd >> 9) & 15
            m, pm, lv, tm = 0, 0, 0, []
            for w1 in (r[b + 4], r[b + 5], r[b + 6]):               # the three inputs
                if w1 & 127:
                    v, what = (nd[w1 & 127] * sx(w1 >> 9, 7)) >> 5, (w1 >> 7) & 3
                    if what == 0:
                        m += v
                    elif what == 1:
                        pm += v
                    elif what == 2:
                        lv += v
                    else:
                        tm.append(v)
            freq = r[A_NOTE + 2 * note] | ((r[A_NOTE + 2 * note + 1] & 0xFF) << 16)
            f = ((freq * (1 if mult == 0 else 2 * mult)) >> 1) & 0xFFFFFF
            f = (f + ((f * det) >> 12)) & 0xFFFFFF
            if pm:                                                  # full scale: an octave up, or down to nothing
                f = max(0, min(0xFFFFFF, f + (((f >> 8) * pm) >> 7)))
            if restart and erose[e]:
                P[i] = 0
            pn = P[i] + f
            wr = pn >> 24
            pn &= 0xFFFFFF
            src = (i - 1) % self.ng
            if sync and wrap[src]:
                pn = 0
            if fbv:
                m += (self.fb1[i] + self.fb2[i]) >> (8 - fbv)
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
                if ((pn >> 19) & 1) and not b19[i]:
                    l = self.lfsr[i]
                    self.lfsr[i] = ((l << 1) | (((l >> 22) ^ (l >> 17)) & 1)) & 0x7FFFFF
                w = sx(self.lfsr[i] >> 7)
            elif wave == 5:
                t, k = self.wt[tsel], ph >> 8
                w = t[k] + (((t[(k + 1) & 255] - t[k]) * (ph & 255)) >> 8)
            elif wave == 6:
                w = 32767
            else:
                q, idx = ph >> 14, (ph >> 4) & 1023
                sv = SINE[1023 - idx if q & 1 else idx]
                w = -sv if q & 2 else sv
            b19[i] = (pn >> 19) & 1
            P[i], wrap[i], msb[i] = pn, wr, (pn >> 23) & 1
            yv = (w * ((ev[e] * level) >> 8)) >> 16
            if lv:                                                  # about full: 0 to twice
                yv = (yv * max(0, min(65535, 32768 + lv))) >> 15
            for v in tm:
                yv = (yv * v) >> 15
            if lv or tm:
                yv = max(-32768, min(32767, yv))
            y[i] = nd[1 + i] = yv
            self.fb2[i], self.fb1[i] = self.fb1[i], yv
            if 1 <= dest <= NC and self.con >> (dest - 1) & 1:
                gsum[dest - 1] += y[i]

    def _chan(self, c):
        r, nd, gsum, cin = self.ram, self.nd, self.gsum, self.cin
        if True:
            b = A_CH + 8 * c
            cc = r[b]
            v = max(-2097152, min(2097151, gsum[c] + cin[c]))      # 22 bits: 64 generators' worth
            gsum[c] = cin[c] = 0
            v = self.cshaper[c](v, (cc >> 4) & 15, (cc >> 2) & 3)
            if cc & 1:
                fres = r[b + 4]
                cut = (r[b + 3] & 0x7FF) + ((nd[r[b + 5] & 127] * sx(fres >> 8, 8)) >> 11)
                v = self.filt[c].run(v, max(0, min(2047, cut)), fres & 15, r[b + 2])
            nd[65 + c] = max(-32768, min(32767, v))
            send = r[b + 6] & 15
            if 1 <= send <= NC and self.con >> (send - 1) & 1:
                cin[send - 1] += (v * sx(r[b + 6] >> 8, 8)) >> 7
            nxt = (cc >> 8) & 15
            if 1 <= nxt <= NC:
                if self.con >> (nxt - 1) & 1:
                    cin[nxt - 1] += v
                return
            vl, vr = min(r[b + 1] & 0x7F, 64), min((r[b + 1] >> 8) & 0x7F, 64)
            if cc & 2:
                if self.con >> 8 & 1:
                    self.AL += v * vl
                    self.AR += v * vr
            else:
                self.L += v * vl
                self.R += v * vr

    def _amp(self, _):
        """The amp: as fm2_model.py's."""
        r, nd = self.ram, self.nd
        AL, AR = self.AL, self.AR
        self.AL = self.AR = 0
        o = A_OUT
        md, ms, mctrl = (r[o + 1] >> 4) & 15, r[o + 1] & 3, r[o + 2]
        fbamt, fbdly, fbsrc = sx(r[o + 4], 16), max(1, r[o + 5] & ((1 << self.dlen) - 1)), r[o + 6] & 127
        dmax = 32767 if self.dlmem else 131071
        if fbsrc:                                                   # a node scales the feedback
            fbamt = (fbamt * nd[fbsrc]) >> 15
        bqc = [[sx(r[o + 0x10 + 10 * k + 2 * i] | (r[o + 0x11 + 10 * k + 2 * i] & 0xFF) << 16, 24) for i in range(5)] for k in (0, 1)]
        out = []
        for ch, a in ((0, AL >> 9), (1, AR >> 9)):
            back = self.dl[ch][(self.dpos - fbdly) & 65535] if fbamt else 0
            if (mctrl & 6) == 6:
                back = self.bq[1][ch].run(back, bqc[1])
            # what the shift drops is kept and added to the next sample's product: nothing is lost
            # on average, so a loop just below 1 dies away at its own rate and not at the rounding's
            p = back * fbamt + self.fberr[ch]
            self.fberr[ch] = p & 0x7FFF if fbamt else 0
            x = max(-2097152, min(2097151, a + (p >> 15)))         # 22 bits, as a channel's input
            v = self.mshaper[ch](x, md, ms)
            if mctrl & 1:
                v = self.bq[0][ch].run(v, bqc[0])
            if (mctrl & 6) == 2:
                v = self.bq[1][ch].run(v, bqc[1])
            self.dl[ch][self.dpos] = max(-dmax - 1, min(dmax, v))
            out.append(v)
        self.dpos = (self.dpos + 1) & 65535
        nd[AMP] = max(-32768, min(32767, (out[0] + out[1]) >> 1))
        ampvol = r[o + 3] & 0xFF
        self.av = [(out[0] * ampvol) >> 5, (out[1] * ampvol) >> 5]

    def _out(self):
        """The mix and the amp's output (if the amp was worked) to one sample."""
        r, o = self.ram, A_OUT
        xl, xr = (self.L >> 9) + self.av[0], (self.R >> 9) + self.av[1]
        self.L = self.R = 0
        self.av = [0, 0]
        xl, xr = max(-2097152, min(2097151, xl)), max(-2097152, min(2097151, xr))      # 22 bits: 64 full scales
        # the DC blocker, its output kept with 10 fraction bits (without them it sticks anywhere within 512 of 0)
        al = self.dcy[0] + ((xl - self.dcx[0]) << 10) - (self.dcy[0] >> 10)
        ar = self.dcy[1] + ((xr - self.dcx[1]) << 10) - (self.dcy[1] >> 10)
        self.dcx, self.dcy = [xl, xr], [al, ar]
        yl, yr = al >> 10, ar >> 10
        mvol = r[o] & 0xFF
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


class Fm2OnBanks:
    """An fm2_model.py patch run on the banks: voice v is note v, envelopes and generators
    4v to 4v + 3 and channel v; a FIXED generator takes its pitch from note 8 + v."""
    def __init__(self, nv=8, os_=2):
        self.nv = nv
        self.s = FmSynth3(ng=4 * nv, nc=nv, os_=os_)
        self.ram = [0] * 512
        self.ram[0x100] = 32
        self.ram[0x112] = 32

    gate = property(lambda self: self.s.gate, lambda self, v: setattr(self.s, 'gate', v & 0xFF))
    peak = property(lambda self: self.s.peak)
    clipped = property(lambda self: self.s.clipped)

    def write_wt(self, table, i, v):
        self.s.write_wt(table, i, v)

    def write(self, addr, data):
        self.ram[addr] = data & 0xFFFF
        if addr < 0x100:
            self._voice(addr >> 5)
        elif addr < 0x120:
            a = A_OUT + (addr - 0x100 if addr < 0x110 else addr - 0x110 + 1)
            self.s.write(a, sx(data, 8) << 8 if a == A_OUT + 4 else data)     # fm2's amount is of 128
        else:
            self.s.write(A_OUT + 0x10 + addr - 0x120, data)

    def _voice(self, v):
        r, s, b = self.ram, self.s, v << 5
        vc = r[b]
        alg, fbv, filt, restart, fmod, amp = vc & 7, (vc >> 3) & 7, (vc >> 6) & 1, (vc >> 7) & 1, (vc >> 8) & 1, (vc >> 9) & 1
        mods, heard = ALG_MODS[alg]
        s.write(A_NOTE + 2 * v, r[b + 1])
        s.write(A_NOTE + 2 * v + 1, r[b + 2])
        f2 = r[b + 24] << 4
        s.write(A_NOTE + 2 * (8 + v), f2 & 0xFFFF)
        s.write(A_NOTE + 2 * (8 + v) + 1, f2 >> 16)
        for o in range(4):
            i = 4 * v + o
            oa = r[b + 4 + 4 * o]
            s.write(A_ENV + 2 * i, r[b + 7 + 4 * o])
            s.write(A_ENV + 2 * i + 1, v)
            s.write(A_GEN + 8 * i, (oa & 0x1FF) | restart << 9 | (fbv if o == 0 else 0) << 10)
            s.write(A_GEN + 8 * i + 1, r[b + 5 + 4 * o])
            s.write(A_GEN + 8 * i + 2, r[b + 6 + 4 * o])
            dest = v + 1 if o in heard and not (fmod and o == 0) else 0
            s.write(A_GEN + 8 * i + 3, ((8 + v) if (oa >> 9) & 1 else v) | i << 4 | dest << 9)
            src = [tap(G(4 * v + k)) for k in mods.get(o, []) if not (fmod and k == 0)] + [0, 0]
            s.write(A_GEN + 8 * i + 4, src[0])
            s.write(A_GEN + 8 * i + 5, src[1])
        c = A_CH + 8 * v
        s.write(c, filt | amp << 1 | (r[b + 20] & 0xFC))
        s.write(c + 1, r[b + 3])
        s.write(c + 2, r[b + 21])
        s.write(c + 3, r[b + 22])
        s.write(c + 4, r[b + 23])
        s.write(c + 5, (4 * v + 1) if fmod else 0)

    def sample(self):
        return self.s.sample()

    def render(self, n):
        return self.s.render(n)
