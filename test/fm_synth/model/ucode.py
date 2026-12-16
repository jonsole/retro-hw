"""The list of steps rtl/fm_synth.v's engine works through, and its table of constants.

    python ucode.py <dir>      writes <dir>/fm_synth_ucode.hex and <dir>/fm_synth_const.hex
    python ucode.py --fields   prints the step's fields as Verilog wires

A step is one word of FIELDS. The engine starts a step every clock, and a step takes four:
  clock 0  its operands are chosen: bus A (to X, 25 bits, or whole as the wide X), bus B (to Y),
           bus C (to C)
  clock 1  ACC <= {0, ACC, C, ACC >> 17} +/- (pas ? wide X : X * Y)
  clock 2  ACC >> sh
  clock 3  R = that, limited, written to a register, the state RAM, a flag
So a step that uses another's result starts LAT clocks after it. A read of the settings (sw), of the
state RAM (st_q), of the constants (cq) or of a wavetable is asked in the step before the one that
uses it. Asm below keeps both rules: it puts in the waits.
"""
import sys

from fm_synth_model import ATT, FALL, GAIN, KTAB, C1, GTAB, TANH

FIELDS = [('as', 4), ('ra', 5), ('bs', 3), ('rb', 5), ('cs', 2), ('imm', 8), ('ae', 1), ('z', 2), ('sub', 1),
          ('pas', 1), ('kz', 1), ('pka', 1), ('pkw', 1),
          ('sh', 5), ('shv', 1), ('sat', 4), ('sz', 1), ('rw', 5),
          ('sr', 3), ('si', 2), ('sj', 7), ('wr', 3), ('wi', 2), ('wj', 7), ('we', 1), ('wd', 2),
          ('sb', 3), ('swd', 6), ('fid', 4), ('nb', 2), ('ct', 3), ('ci', 1), ('cj', 4),
          ('m', 5), ('m2', 4), ('fsrc', 3), ('fd', 3), ('fwe', 1), ('xf', 2), ('xd', 3),
          ('pc', 5), ('pi', 1), ('bc', 5), ('bi', 1), ('bt', 10), ('nx', 1), ('hk', 2), ('hj', 4), ('hm', 1), ('call', 1), ('ret', 1), ('cg', 1)]
WIDTH = 160
assert sum(w for _, w in FIELDS) <= WIDTH

# bus A, bus B, bus C
A_RF, A_ST, A_WAVE, A_CQ, A_FREQ, A_IMM, A_HPRE, A_HQA, A_WT, A_SHAPE, A_GT, A_DIV, A_FX, A_DL, A_COEF = range(15)
B_RF, B_FX, B_CQ, B_IMM, B_LO, B_HI, B_SPC, B_DET = range(8)
C_RF, C_ST, C_POW, C_ST16 = 0, 1, 2, 3       # (the last: the state RAM's word, 16 places up)
Z_0, Z_ACC, Z_C, Z_ACC17 = range(4)
S_NONE, S_S16, S_S22, S_S32, S_U16, S_U24, S_M24, S_U11, S_S18, S_M15 = range(10)
# the state RAM's regions, and how a place in one is picked
ND, LV, EK, PH, FB, LF, CH, OUT = range(8)
I_IMM, I_IX, I_NP, I_CP = range(4)
W_R, W_LF, W_EK, W_ZERO = range(4)
# the settings' banks
NOTE, ENV, GEN, CHN, OUTS, BQS, ONS = 1, 2, 3, 4, 5, 6, 7
# the constants' tables
T_ATT, T_FALL, T_MISC, T_GAIN, T_KTAB, T_HTAP = range(6)
MISC = [1118464, 1024, 256, 65536]      # a sustain level's step (4369 << 8); and three powers of 2
# strobes when a step starts, and at its third clock
(M_EBEG, M_EKEY, M_GA, M_GB, M_GD, M_IN, M_FLO, M_LF, M_PHST, M_LFSTEP, M_ROSE, M_DLB, M_DLRD, M_START,
 M_CSEND, M_C0, M_CF, M_NPTR, M_RPINC, M_SIDE, M_AMPD, M_BQ, M_CPS, M_FBD, M_DPINC, M_NEXT, M_INW, M_LDMK, M_ES) = range(1, 30)
M_W2 = M_ROSE                           # (the generator's third word: is there a detune)
M2_PH, M2_PN, M2_ESMAX, M2_SETES, M2_OUTL, M2_OUTR, M2_HW, M2_XD, M2_CUT, M2_DIV, M2_DLW = range(1, 12)
F_N, F_Z, F_LE = 0, 1, 2
X_FXZ, X_EQ, X_STZ = 1, 2, 3            # a flag as a step starts: the field is 0; it is imm; the state RAM's word is 0
CONDS = {'never': 0, 'F0': 1, 'F1': 2, 'F2': 3, 'F3': 4, 'F4': 5, 'F5': 6, 'F6': 7, 'F7': 8, 'ixeq': 9, 'tick': 10,
         'edone': 11, 'esA': 0, 'esD': 12, 'esR': 13, 'whk': 14, 'anywh': 15, 'wt': 16, 'fbnz': 17, 'pv': 18, 'camp': 19, 'drv': 20, 'filt': 21, 'side': 22, 'kedge': 23, 'esS': 24, 'noin': 25, 'eidle': 26, 'det0': 27, 'dlrdy': 28, 'mkz': 29, 'ampon': 30, 'con': 31}
COND_READS = {'esA': 'es2', 'esD': 'es2', 'esR': 'es2', 'whk': 'wh', 'anywh': 'wh', 'wt': 'ga', 'fbnz': 'ga',
              'pv': 'pv', 'camp': 'pv', 'ixeq': 'ix', 'drv': 'cf', 'filt': 'cf', 'side': 'side', 'kedge': 'es2', 'esS': 'es2', 'noin': 'wh', 'eidle': 'es2', 'det0': 'det0'}
# what a strobe sets, ready the clock after
M_SETS = {M_EBEG: ('nptr', 'nt', 'es2'), M_EKEY: ('es2',), M_ES: ('es2',), M_GA: ('ga',), M_INW: ('wh',), M_GD: ('nptr', 'nt', 'cptr', 'pv'),
          M_IN: ('nptr', 'wh'), M_CSEND: ('cptr', 'pv'), M_C0: ('cptr', 'pv'),
          M_LF: ('lf',), M_LFSTEP: ('lf',), M_ROSE: ('det0', 'rose'), M_CF: ('cf',), M_NPTR: ('nptr',), M_RPINC: ('rp',), M_SIDE: ('side',), M_AMPD: ('cf',), M_BQ: ('cptr', 'bqk'),
          M_CPS: ('cptr',), M_FBD: ('fbd',)}
M2_SETS = {M2_PH: (('w', 1),), M2_PN: ('p19',), M2_ESMAX: ('es2',), M2_SETES: ('es2',), M2_XD: (('shp', 3),),
           M2_CUT: (('g', 1),), M2_DIV: (('div', 15),)}

REG = {n: i for i, n in enumerate(
    'ZERO E T DS D F F8 PN IN0 IN1 IN2 FBT EV GG W YV LVG Y V SND X1 TT D10 AL YL HA BX CT G K GK K8'.split())}
# a channel's filter uses the generator's (the channels are worked after the generators)
REG.update(Q0=1, Q1=2, Q2=3, Q3=4, Q4=5, BXF=6, BX1=7, BX2=8, BY1=9, BY2=10, BYY=11, FBA=12, P=13, PX=14, AA=15, O0=16)
REG.update(DD=1, A1=2, A2=3, XF=4, IC1=5, IC2=6, V3=7, V1=8, T2=9, V2=10, T3=11, KV=12, HP=13, M1=14, MH=15, KH=16)
assert max(REG.values()) < 32


# The fields of a settings word a step can pick: (first bit, bits, signed, held to 64)
FIELD = [(0, 4, 0, 0), (4, 4, 0, 0), (8, 4, 0, 0), (12, 4, 0, 0), (0, 8, 0, 0), (8, 8, 1, 0), (9, 7, 1, 0), (0, 11, 0, 0),
         (0, 7, 0, 1), (8, 7, 0, 1), (0, 16, 1, 0), (0, 1, 0, 0), (1, 2, 0, 0), (0, 7, 0, 0)]


def fx(k, w, s=0, clip=0):
    """A field of the settings word: w bits from bit k, signed or not, held to 64 or not. With it
    goes the nibble it starts in: a table's index, or the nibble itself on bus A."""
    return dict(fid=FIELD.index((k, w, s, clip)), nb=k >> 2)


class Asm:
    LAT = 4

    def __init__(self, before=None):
        """before: the exits of each unit from an earlier assembly of the same steps (see unit)."""
        self.before, self.exits, self.kind = before or {}, {}, None
        self.words, self.ready, self.sw = [], {}, None
        self.labels, self.fix, self.edges = {}, [], {}
        self.barrier, self.dead, self.pst = 0, False, None
        self.back = None                # where a unit goes when it ends: to its kind's next part

    def _new(self):
        self.words.append({})
        return self.words[-1]

    def wait(self, *res, lead=0):
        """Waits until these are ready for a step lead clocks from now."""
        while any(self.ready.get(r, 0) > len(self.words) + lead for r in res):
            self._new()

    @staticmethod
    def _cell(reg, how, j):
        """The kind of place in the state RAM: a write to one must land before another step reads it."""
        return 'st%d.%d' % (reg, j >> 3 if reg == CH else j if reg == OUT else 0)

    def op(self, reads=(), writes=(), sw=None, st=None, cq=None, wt=None, hist=None, adj=False, old=False, **f):
        """old: the state RAM is read for what it held before a write still on its way."""
        f = dict(f)
        reads = list(reads)
        for k in ('pc', 'bc'):
            if k in f and isinstance(f[k], str):
                if f[k] in COND_READS:
                    reads.append(COND_READS[f[k]])
                elif f[k][0] == 'F':
                    reads.append(f[k])
                f[k] = CONDS[f[k]]
        for k in ('ra', 'rb', 'rw'):
            if isinstance(f.get(k), str):
                if k != 'rw':
                    reads.append(f[k])
                f[k] = REG[f[k]]
        if any(k in f for k in ('as', 'bs', 'z', 'pas')) and 'ae' not in f:
            f['ae'] = 1
        pre, early = {}, []
        if sw is not None and sw != self.sw:
            pre.update(sb=sw[0], swd=sw[1])
            if sw[0] == NOTE:
                early.append('nt')
            if sw[0] == BQS:
                early.append('bqk')
        if st is not None and len(self.words) == self.barrier and tuple(st) + (0,) * (3 - len(st)) == self.pst:
            st = None                       # (the word that came here asked for it)
        self.pst = None
        if st is not None:
            pre.update(sr=st[0], si=st[1], sj=st[2] if len(st) > 2 else 0)
            early += {I_NP: ['nptr'], I_CP: ['cptr'], I_IX: ['ix']}.get(st[1], [])
            if not old:
                early.append(self._cell(st[0], st[1], st[2] if len(st) > 2 else 0))
        if cq is not None:
            pre.update(ct=cq[0], ci=1, cj=cq[1])
        if wt is not None:
            pre.update(nx=wt)
            early.append('w')
        if hist is not None:                # (ring, tap) or (ring, 0, 1) for the middle of ring 2
            pre.update(hk=hist[0], hj=hist[1], hm=hist[2] if len(hist) > 2 else 0)
            early += ['rp', 'hs%d' % hist[0]]
        if f.get('we'):
            reads += {I_NP: ['nptr'], I_CP: ['cptr'], I_IX: ['ix']}.get(f.get('wi', 0), [])
        n0 = len(self.words)
        self.wait(*reads)
        if pre:
            self.wait(*early, lead=-1)
            last = self.words[-1] if len(self.words) > self.barrier else None
            if last is None or any(k in last and last[k] != v for k, v in pre.items()):
                last = self._new()
            last.update(pre)
        assert not adj or len(self.words) == n0, 'a step that had to follow its neighbour could not'
        if sw is not None:
            self.sw = sw
        w = self._new()
        w.update(f)
        t = len(self.words) - 1
        for r in writes:
            r, extra = r if isinstance(r, tuple) else (r, 0)
            self.ready[r] = t + self.LAT + extra
        if 'rw' in f:
            for k, v in REG.items():
                if v == f['rw']:
                    self.ready[k] = t + self.LAT
        if f.get('fwe'):
            self.ready['F%d' % f['fd']] = t + self.LAT
        if f.get('we'):
            self.ready[self._cell(f['wr'], f.get('wi', 0), f.get('wj', 0))] = t + self.LAT
        if f.get('m2') == M2_HW:
            self.ready['hs%d' % f.get('hk', 0)] = t + self.LAT
        if f.get('xf'):
            self.ready['F%d' % f['xd']] = t + 1
        for r in M_SETS.get(f.get('m'), ()):
            self.ready[r] = t + 1
        for r in M2_SETS.get(f.get('m2'), ()):
            r, extra = r if isinstance(r, tuple) else (r, 0)
            self.ready[r] = t + self.LAT + extra
        return t

    def br(self, cond, target, inv=0, **f):
        t = self.op(bc=cond, bi=inv, **f)
        self.fix.append((t, target))
        self.edges.setdefault(target, []).append((t + 1, dict(self.ready)))
        if cond == 'never' and inv:
            self.dead = True

    def jmp(self, target, **f):
        self.br('never', target, 1, **f)

    def label(self, name, loop=False, sw=None):
        """sw: the settings word every way here has left in sw."""
        t = len(self.words)
        if not loop:
            srcs = ([] if self.dead else [(t, self.ready)]) + self.edges.get(name, [])
            new = {}
            for base, rd in srcs:
                for r, v in rd.items():
                    if v > base:
                        new[r] = max(new.get(r, 0), t + v - base)
            self.ready = new
        self.sw, self.barrier, self.dead = sw, t, False
        assert name not in self.labels, 'the label %s twice' % name
        self.labels[name] = t

    def _settle(self, skip=()):
        while any(v > len(self.words) + 1 for r, v in self.ready.items() if r not in skip):
            self._new()

    def sub(self, name):
        """A routine starts: it is called with nothing under way, and goes back the same."""
        assert self.dead
        self.ready = {}
        self.label(name, loop=True)

    def call(self, name, skip=()):
        self._settle(skip)
        t = self.op(bc='never', bi=1, call=1)
        self.fix.append((t, name))
        self.ready, self.sw, self.barrier = {}, None, len(self.words)

    def ret(self):
        self._settle()
        self.op(ret=1)
        self.dead = True

    def org(self, n):
        assert self.dead and len(self.words) <= n
        while len(self.words) < n:
            self._new()

    def unit(self, name, sw=None, st=None, gap=None):
        """A unit starts (an envelope, a generator ...): whatever the one before left under way has landed. sw, st: what
        the word that jumps here has asked the settings and the state RAM for."""
        assert self.dead
        # gap: the steps between the last step of one unit of this kind and the first of the next. With
        # fewer than three, what the one before left under way has not all landed: it is carried over
        # from that unit's exits (as an earlier assembly found them), and op waits where it matters
        self.ready, t = {}, len(self.words)
        for base, rd in (self.before.get(name, []) if gap is not None else []):
            for r, v in rd.items():
                if v > base + gap:
                    self.ready[r] = max(self.ready.get(r, 0), t + v - base - gap)
        self.kind = name
        self.label(name, loop=True)
        self.sw, self.pst = sw, st

    def next_if(self, cond, inv=0, **f):
        t = self.op(bc=cond, bi=inv, **f)
        self.fix.append((t, self.back))
        self.exits.setdefault(self.kind, []).append((t + 1, dict(self.ready)))

    def next(self, **f):
        """A unit ends: to its kind's next part."""
        t = self.op(bc='never', bi=1, **f)
        self.fix.append((t, self.back))
        self.exits.setdefault(self.kind, []).append((t + 1, dict(self.ready)))
        self.dead = True

    def loop(self, name, **f):
        """Back to a label already placed, with everything under way finished first."""
        while any(v > len(self.words) + 1 for v in self.ready.values()):
            self._new()
        t = self.op(bc='never', bi=1, **f)
        self.fix.append((t, name))
        self.dead = True

    def hex(self):
        for t, name in self.fix:
            self.words[t]['bt'] = self.labels[name]
        assert len(self.words) <= 512, len(self.words)
        out = []
        for w in self.words + [{}] * (512 - len(self.words)):
            v, pos = 0, 0
            for n, width in FIELDS:
                x = w.get(n, 0)
                assert 0 <= x < 1 << width, (n, x)
                v |= x << pos
                pos += width
            assert not set(w) - {n for n, _ in FIELDS}, set(w) - {n for n, _ in FIELDS}
            out.append('%0*x' % (WIDTH // 4, v))
        return '\n'.join(out) + '\n'


def stw(reg, how, j=0, wd=W_R):
    """A write to the state RAM, at a step's third clock."""
    return dict(we=1, wr=reg, wi=how, wj=j, wd=wd)


def program(before=None):
    a = Asm(before)
    op, br, jmp, label = a.op, a.br, a.jmp, a.label

    label('IDLE', loop=True)
    br('tick', 'IDLE', 1)
    jmp('PRE', m=M_START, sb=OUTS, swd=5)
    # as a sample starts: how far back the feedback's delay is read, and (in the machine's memory) where
    # it is; its two words are asked for
    a.unit('PRE', sw=(OUTS, 5))
    op(sw=(OUTS, 5), m=M_FBD)
    op(sw=(OUTS, 7), m=M_DLB, imm=0)
    op(sw=(OUTS, 8), m=M_DLB, imm=1)
    op(sw=(ONS, 4), m=M_LDMK, imm=3)    # the channels that are on, and the amp: what is sent to one that is off is lost
    a.back = 'EGO'
    a.next(m=M_DLRD)

    def parts(kind, words, pre):
        """The parts of a kind that are on, the lowest number first: their bits are read (two words of
        16; the channels' were, as the sample started), and for each its unit is worked, the word that jumps
        there asking for the unit's first reads. From a unit's last step to the next one's first is
        two clocks: what it left under way has not all landed (unit's gap)."""
        label(kind + 'ON', loop=True)
        if words:
            op(sb=ONS, swd=words[0])
            op(sb=ONS, swd=words[1], m=M_LDMK, imm=0)
            op(m=M_LDMK, imm=1)
        else:
            op(m=M_LDMK, imm=2)
        label(kind + 'MORE', loop=True)
        br('mkz', {'G': 'CON', 'C': 'AON'}[kind], m=M_NEXT)
        jmp({'G': 'GEN', 'C': 'CHAN'}[kind], **pre)
        a.back = kind + 'MORE'

    # ------------------------------------------------------------ an envelope
    # state: its level (LV), and EK: its state, its key, and whether the key went down this sample
    # (worked by a unit of their own in the core, as the sample starts: the steps wait for it here)
    label('EGO', loop=True)
    op(m=M_EBEG)
    label('EWAIT', loop=True)
    br('edone', 'EWAIT', 1)

    # ------------------------------------------------------------ a generator
    parts('G', (2, 3), dict(sb=GEN, swd=0, sr=PH, si=I_NP))
    a.unit('GEN', sw=(GEN, 0), st=(PH, I_NP, 0), gap=2)
    op(sw=(GEN, 0), st=(PH, I_NP, 0), m=M_GA)                           # and the generator before's wrap and top bit
    op(sw=(GEN, 3), m=M_GD)
    op(sw=(GEN, 4), m=M_INW, imm=0)
    op(sw=(NOTE, 0), m=M_FLO)
    op(sw=(NOTE, 1), reads=['ga'], **{'as': A_FREQ}, bs=B_SPC, imm=2, z=Z_0, sh=1, sat=S_M24, rw='F')
    # its own last two outputs, which bend it: the node is the last, and becomes the one before
    op(sw=(GEN, 5), st=(ND, I_IX, 1), m=M_INW, imm=1, **{'as': A_ST}, pas=1, z=Z_0, **stw(FB, I_IX))
    op(sw=(GEN, 6), st=(FB, I_IX), adj=True, old=True, m=M_INW, imm=2, **{'as': A_ST}, pas=1, z=Z_ACC, shv=1, rw='FBT')
    op(sw=(GEN, 2), st=(LV, I_NP, 32), m=M_W2, **{'as': A_ST}, bs=B_FX, **fx(0, 8), z=Z_0, sh=8, rw='GG')    # envelope by level
    br('det0', 'NODET', sw=(GEN, 1), m=M_GB)
    op(sw=(GEN, 2), **{'as': A_RF}, ra='F', bs=B_DET, **fx(8, 8, 1), z=Z_0, sh=12, sat=S_M24, rw='F')
    label('NODET')
    br('noin', 'GSLOW', 1)

    # with no inputs: the phase moves on and is bent by itself, and the wave by its level goes to its
    # node and its channel
    op(st=(PH, I_IX), reads=['rose', 'ga'], m=M_PHST, cs=C_ST, kz=1, **{'as': A_RF}, ra='F', pas=1, z=Z_C,
       sat=S_M24, sz=1, rw='PN', **stw(PH, I_IX), m2=M2_PN)
    op(st=(LF, I_IX), m=M_LF)
    a.wait('PN', 'FBT', 'p19', lead=1)
    op(**{'as': A_RF}, ra='PN', pas=1, z=Z_0)
    op(adj=True, cq=(T_MISC, 1), reads=['p19', 'lf'], m=M_LFSTEP, **{'as': A_RF}, ra='FBT', bs=B_CQ, z=Z_ACC,
       pka=1, pc='fbnz', sh=8, m2=M2_PH)
    op(reads=['lf'], **stw(LF, I_IX, 0, W_LF))
    br('wt', 'WAVE')
    op(reads=['w', 'lf'], **{'as': A_WAVE}, bs=B_RF, rb='GG', z=Z_0, sh=16, **stw(ND, I_IX, 1))
    a.next(st=(CH, I_CP, 0), reads=['w', 'lf'], cs=C_ST16, **{'as': A_WAVE}, bs=B_RF, rb='GG', z=Z_C, sh=16,
           **stw(CH, I_CP, 0), pkw=1, pc='pv')

    label('GSLOW')
    for k in range(3):                  # its inputs: each node by its amount; one that is not used is passed by
        br('whk', 'IN%dX' % k, imm=k << 2 | 16, sb=GEN, swd=4 + k)
        a.sw = (GEN, 4 + k)
        op(sw=(GEN, 4 + k), m=M_IN, imm=k)
        op(sw=(GEN, 4 + k), st=(ND, I_NP), **{'as': A_ST}, bs=B_FX, **fx(9, 7, 1), z=Z_0, sh=5, rw='IN%d' % k)
        label('IN%dX' % k)
    # the phase moves on (with a pitch input, by PITCH's steps)
    PN = dict(st=(PH, I_IX), reads=['rose', 'ga'], m=M_PHST, cs=C_ST, kz=1, **{'as': A_RF}, ra='F', pas=1, z=Z_C,
              sat=S_M24, sz=1, rw='PN', **stw(PH, I_IX), m2=M2_PN)
    br('anywh', 'PITCH', imm=1)
    op(**PN)
    label('BEND')
    # the phase, bent: by the bend inputs and by itself. The noise steps when bit 19 of the phase rises
    op(st=(LF, I_IX), m=M_LF)
    a.wait('PN', 'IN0', 'IN1', 'IN2', 'FBT', 'p19', lead=1)
    op(**{'as': A_RF}, ra='PN', pas=1, z=Z_0)
    op(adj=True, cq=(T_MISC, 1), **{'as': A_RF}, ra='IN0', bs=B_CQ, z=Z_ACC, pka=1, pc='whk', imm=0)
    op(adj=True, cq=(T_MISC, 1), reads=['p19', 'lf'], m=M_LFSTEP, **{'as': A_RF}, ra='IN1', bs=B_CQ, z=Z_ACC, pka=1, pc='whk', imm=4)
    op(adj=True, cq=(T_MISC, 1), reads=['lf'], **{'as': A_RF}, ra='IN2', bs=B_CQ, z=Z_ACC, pka=1, pc='whk', imm=8,
       **stw(LF, I_IX, 0, W_LF))
    op(adj=True, cq=(T_MISC, 1), **{'as': A_RF}, ra='FBT', bs=B_CQ, z=Z_ACC, pka=1, pc='fbnz', sh=8, m2=M2_PH)
    # the wave by its level, to its node and its channel: at once, if no input moves its level
    label('WAVE')
    br('anywh', 'WLEV', imm=2)
    br('anywh', 'WLEV', imm=3)
    br('wt', 'WTQ')
    op(reads=['w', 'lf'], **{'as': A_WAVE}, bs=B_RF, rb='GG', z=Z_0, sh=16, **stw(ND, I_IX, 1))
    a.next(st=(CH, I_CP, 0), reads=['w', 'lf'], cs=C_ST16, **{'as': A_WAVE}, bs=B_RF, rb='GG', z=Z_C, sh=16,
           **stw(CH, I_CP, 0), pkw=1, pc='pv')
    label('WTQ')                        # a wavetable's is between two of its samples
    a.wait('w', lead=-1)
    op(wt=0, **{'as': A_WT}, bs=B_SPC, imm=1, z=Z_0)
    op(wt=1, adj=True, **{'as': A_WT}, bs=B_SPC, imm=0, z=Z_ACC, sh=8, rw='W')
    op(**{'as': A_RF}, ra='W', bs=B_RF, rb='GG', z=Z_0, sh=16, **stw(ND, I_IX, 1))
    a.next(st=(CH, I_CP, 0), cs=C_ST16, **{'as': A_RF}, ra='W', bs=B_RF, rb='GG', z=Z_C, sh=16,
           **stw(CH, I_CP, 0), pkw=1, pc='pv')
    # the pitch inputs: full scale an octave up, or down to nothing
    label('PITCH')
    op(**{'as': A_RF}, ra='F', pas=1, z=Z_0, sh=8, rw='F8')
    a.wait('F8', 'IN0', 'IN1', 'IN2', lead=1)
    op(**{'as': A_RF}, ra='F', bs=B_IMM, imm=128, z=Z_0)
    for k in range(3):
        op(adj=True, **{'as': A_RF}, ra='F8', bs=B_RF, rb='IN%d' % k, z=Z_ACC, pka=1, pc='whk', imm=k << 2 | 1,
           **(dict(sh=7, sat=S_U24, rw='F') if k == 2 else {}))
    op(**PN)
    jmp('BEND')
    # with an input that moves its level
    label('WLEV')
    br('wt', 'WT')
    op(reads=['w', 'lf'], **{'as': A_WAVE}, bs=B_RF, rb='GG', z=Z_0, sh=16, rw='YV')
    jmp('LEVEL')
    label('WT')                         # a wavetable's is between two of its samples
    a.wait('w', lead=-1)
    op(wt=0, **{'as': A_WT}, bs=B_SPC, imm=1, z=Z_0)
    op(wt=1, adj=True, **{'as': A_WT}, bs=B_SPC, imm=0, z=Z_ACC, sh=8, rw='W')
    op(**{'as': A_RF}, ra='W', bs=B_RF, rb='GG', z=Z_0, sh=16, rw='YV')
    label('LEVEL')
    # the inputs that move the level: about full, then times
    br('anywh', 'NOLV', 1, imm=2)
    a.wait('IN0', 'IN1', 'IN2', lead=1)
    op(cs=C_POW, imm=15, z=Z_C, pka=1, pc='never')
    for k in range(3):
        op(adj=True, **{'as': A_RF}, ra='IN%d' % k, pas=1, z=Z_ACC, pka=1, pc='whk', imm=k << 2 | 2,
           **(dict(sat=S_U16, rw='LVG') if k == 2 else {}))
    op(**{'as': A_RF}, ra='YV', bs=B_RF, rb='LVG', z=Z_0, sh=15, rw='YV')
    label('NOLV')
    for k in range(3):
        br('whk', 'NT%d' % k, 1, imm=k << 2 | 3)
        op(**{'as': A_RF}, ra='YV', bs=B_RF, rb='IN%d' % k, z=Z_0, sh=15, rw='YV')
        label('NT%d' % k)
    # its output, to its node and its channel
    op(**{'as': A_RF}, ra='YV', pas=1, z=Z_0, sat=S_S16, rw='Y', **stw(ND, I_IX, 1))
    op(st=(CH, I_CP, 0), cs=C_ST, **{'as': A_RF}, ra='Y', pas=1, z=Z_C, **stw(CH, I_CP, 0), pkw=1, pc='pv')
    a.next()

    # ------------------------------------------------------------ a channel
    # state: what the generators put in it this sample (0), and what other channels did (1)
    parts('C', (), dict(sb=CHN, swd=0))
    a.unit('CHAN', sw=(CHN, 0), gap=2)
    op(sw=(CHN, 0), m=M_CF)
    op(st=(CH, I_IX, 0), **{'as': A_ST}, pas=1, z=Z_0, **stw(CH, I_IX, 0, W_ZERO))
    op(st=(CH, I_IX, 8), adj=True, **{'as': A_ST}, pas=1, z=Z_ACC, sat=S_S22, rw='V', **stw(CH, I_IX, 8, W_ZERO))
    # its filter's numbers first (4.8), so that the division is under way while its distortion is worked:
    # g for its cutoff, k for its resonance, and a1 = 1 / (1 + g(g + k))
    br('filt', 'NOPREP', 1, sw=(CHN, 5), **fx(0, 7), xf=X_FXZ, xd=0)    # F0: no node moves its cutoff
    op(sw=(CHN, 4), ct=T_KTAB, nb=0)
    op(adj=True, sw=(CHN, 5), m=M_NPTR, **{'as': A_CQ}, pas=1, z=Z_0, rw='K')
    br('F0', 'CUT0')
    op(sw=(CHN, 4), st=(ND, I_NP), **{'as': A_ST}, bs=B_FX, **fx(8, 8, 1), z=Z_0, sh=11, rw='CT')
    op(sw=(CHN, 3), cs=C_RF, rb='CT', **{'as': A_IMM}, imm=1, bs=B_FX, **fx(0, 11), z=Z_C, sat=S_U11, m2=M2_CUT)
    jmp('CUTD')
    label('CUT0')
    op(sw=(CHN, 3), **{'as': A_IMM}, imm=1, bs=B_FX, **fx(0, 11), z=Z_0, sat=S_U11, m2=M2_CUT)
    label('CUTD')
    op(**{'as': A_RF}, ra='K', bs=B_IMM, imm=8, z=Z_0, rw='K8')
    op(reads=['g', 'K'], **{'as': A_GT}, pas=1, z=Z_0, rw='G')
    op(adj=True, cq=(T_MISC, 1), **{'as': A_RF}, ra='K', bs=B_CQ, z=Z_ACC, rw='GK')
    a.wait('G', 'GK')
    op(**{'as': A_RF}, ra='G', bs=B_LO, rb='GK', z=Z_0)
    op(adj=True, **{'as': A_RF}, ra='G', bs=B_HI, rb='GK', z=Z_ACC17, sh=7, m2=M2_DIV)
    label('NOPREP')
    # its filter: a state variable filter, its low, band and high outputs mixed. With a distortion
    # first, the division is long done when that comes back; without, it is waited for here
    def filter_head():
        op(cq=(T_MISC, 2), **{'as': A_RF}, ra='V', bs=B_CQ, z=Z_0, rw='XF')
        op(st=(CH, I_IX, 16), **{'as': A_ST}, pas=1, z=Z_0, rw='IC1')
        op(st=(CH, I_IX, 24), **{'as': A_ST}, pas=1, z=Z_0, rw='IC2')
        op(cs=C_RF, rb='XF', **{'as': A_RF}, ra='IC2', pas=1, sub=1, z=Z_C, rw='V3')
    br('drv', 'DODRV')
    br('filt', 'NOFILT', 1)
    filter_head()
    a.wait('div', 'G')
    jmp('FBODY')
    label('DODRV')
    a.call('DIST', skip=('div',))
    br('filt', 'NOFILT', 1)
    filter_head()
    label('FBODY')                                                      # a2 = g a1
    op(cs=C_POW, imm=23, **{'as': A_DIV}, bs=B_LO, rb='G', z=Z_C)
    op(adj=True, **{'as': A_DIV}, bs=B_HI, rb='G', z=Z_ACC17, sh=7, rw='A2')
    a.wait('IC1')                                                       # band: v1 = a1 ic1 + a2 v3
    a.wait('A2', 'V3', lead=1)
    op(cs=C_POW, imm=23, **{'as': A_DIV}, bs=B_LO, rb='IC1', z=Z_C)
    op(adj=True, **{'as': A_RF}, ra='A2', bs=B_LO, rb='V3', z=Z_ACC)
    op(adj=True, **{'as': A_DIV}, bs=B_HI, rb='IC1', z=Z_ACC17)
    op(adj=True, **{'as': A_RF}, ra='A2', bs=B_HI, rb='V3', z=Z_ACC, sh=7, rw='V1')
    a.wait('V1')                                                        # low: v2 = ic2 + g v1
    op(cs=C_POW, imm=23, **{'as': A_RF}, ra='G', bs=B_LO, rb='V1', z=Z_C)
    op(adj=True, **{'as': A_RF}, ra='G', bs=B_HI, rb='V1', z=Z_ACC17, sh=7, rw='T2')
    op(cs=C_POW, imm=13, **{'as': A_RF}, ra='K', bs=B_LO, rb='V1', z=Z_C, sh=14, rw='T3')   # k v1, in two parts
    op(**{'as': A_RF}, ra='K8', bs=B_HI, rb='V1', z=Z_0, rw='KH')
    op(**{'as': A_RF}, ra='V1', pas=1, z=Z_0)                           # the states: 2 v - ic, held to 32 bits
    op(adj=True, **{'as': A_RF}, ra='V1', pas=1, z=Z_ACC)
    op(adj=True, **{'as': A_RF}, ra='IC1', pas=1, sub=1, z=Z_ACC, sat=S_S32, **stw(CH, I_IX, 16))
    op(cs=C_RF, rb='IC2', **{'as': A_RF}, ra='T2', pas=1, z=Z_C, rw='V2')
    a.wait('T3')                                                        # high: x - k v1 - v2
    a.wait('KH', lead=1)
    a.wait('V2', lead=2)
    op(cs=C_RF, rb='XF', **{'as': A_RF}, ra='T3', pas=1, sub=1, z=Z_C)
    op(adj=True, **{'as': A_RF}, ra='KH', pas=1, sub=1, z=Z_ACC)
    op(adj=True, **{'as': A_RF}, ra='V2', pas=1, sub=1, z=Z_ACC, rw='HP')
    op(**{'as': A_RF}, ra='V2', pas=1, z=Z_0)
    op(adj=True, **{'as': A_RF}, ra='V2', pas=1, z=Z_ACC)
    op(adj=True, **{'as': A_RF}, ra='IC2', pas=1, sub=1, z=Z_ACC, sat=S_S32, **stw(CH, I_IX, 24))
    a.wait('HP', lead=2)                                                # the mix, in two halves
    op(sw=(CHN, 2), cs=C_POW, imm=11, **{'as': A_FX}, **fx(0, 4), bs=B_LO, rb='V2', z=Z_C)
    op(adj=True, **{'as': A_FX}, **fx(4, 4), bs=B_LO, rb='V1', z=Z_ACC)
    op(adj=True, **{'as': A_FX}, **fx(8, 4), bs=B_LO, rb='HP', z=Z_ACC, sh=12, rw='M1')
    op(sw=(CHN, 2), **{'as': A_FX}, **fx(0, 4), bs=B_HI, rb='V2', z=Z_0)
    op(adj=True, **{'as': A_FX}, **fx(4, 4), bs=B_HI, rb='V1', z=Z_ACC)
    op(adj=True, **{'as': A_FX}, **fx(8, 4), bs=B_HI, rb='HP', z=Z_ACC, rw='MH')
    op(cs=C_RF, rb='M1', **{'as': A_RF}, ra='MH', bs=B_IMM, imm=32, z=Z_C, sat=S_S16, rw='V')
    a.wait('V')
    label('NOFILT')
    op(sw=(CHN, 6), m=M_CSEND, **{'as': A_RF}, ra='V', pas=1, z=Z_0, sat=S_S16, **stw(ND, I_IX, 65))     # its node
    br('pv', 'NOSEND', 1)               # its send
    op(sw=(CHN, 6), **{'as': A_RF}, ra='V', bs=B_FX, **fx(8, 8, 1), z=Z_0, sh=7, rw='SND')
    op(st=(CH, I_CP, 8), cs=C_ST, **{'as': A_RF}, ra='SND', pas=1, z=Z_C, **stw(CH, I_CP, 8))
    label('NOSEND')
    # into another channel, or by its volumes to the mix or to the amp
    op(sw=(CHN, 0), m=M_C0)
    br('pv', 'CNEXT')
    br('camp', 'CAMP')
    for base in (0, 48):
        if base:
            label('CAMP')
        on = dict(pkw=1, pc='ampon') if base else {}                   # (to the amp only if it is on)
        op(sw=(CHN, 1), st=(OUT, I_IMM, base), cs=C_ST, **{'as': A_RF}, ra='V', bs=B_FX, **fx(0, 7, 0, 1), z=Z_C,
           **stw(OUT, I_IMM, base), **on)
        a.next(sw=(CHN, 1), st=(OUT, I_IMM, base + 1), cs=C_ST, **{'as': A_RF}, ra='V', bs=B_FX, **fx(8, 7, 0, 1), z=Z_C,
               **stw(OUT, I_IMM, base + 1), **on)
    label('CNEXT')                      # (into the other channel only if that is on)
    a.next(st=(CH, I_CP, 8), reads=['pv'], cs=C_ST, **{'as': A_RF}, ra='V', pas=1, z=Z_C, **stw(CH, I_CP, 8), pkw=1, pc='con')

    # ------------------------------------------------------------ the amp
    # state, a side: what the feedback's shift dropped (8), the channels' sum (48), its output by its
    # volume (56), and each biquad's last two inputs and outputs (16 to 47)
    label('AON', loop=True)             # the amp, if it is on
    br('ampon', 'TOOUT', 1)
    jmp('AMP')
    a.back = 'TOOUT'
    a.unit('AMP')
    op(sw=(OUTS, 2), **fx(0, 1), xf=X_FXZ, xd=3)                        # F3: no first biquad
    op(sw=(OUTS, 2), **fx(1, 2), xf=X_EQ, imm=3, xd=4)                  # F4: the second is in the feedback
    op(sw=(OUTS, 2), **fx(1, 2), xf=X_EQ, imm=1, xd=1)                  # F1: the second is after the first
    op(sw=(OUTS, 6), m=M_NPTR, **fx(0, 7), xf=X_FXZ, xd=2)              # the feedback's amount: by a node, or as it is
    br('F2', 'FBPLAIN')
    op(sw=(OUTS, 4), st=(ND, I_NP), **{'as': A_ST}, bs=B_FX, **fx(0, 16, 1), z=Z_0, sh=15, rw='FBA', fwe=1, fd=2, fsrc=F_Z)
    jmp('FBGOT')
    label('FBPLAIN')
    op(sw=(OUTS, 4), **{'as': A_IMM}, imm=1, bs=B_FX, **fx(0, 16, 1), z=Z_0, rw='FBA', fwe=1, fd=2, fsrc=F_Z)
    label('FBGOT')                                                      # F2: there is no feedback
    label('AWAIT', loop=True)           # (the delay's two words, from the machine's memory)
    br('dlrdy', 'AWAIT', 1)
    op(m=M_SIDE, imm=0)
    label('ASIDE', loop=True)
    op(m=M_CPS)
    a.wait('side', lead=-1)
    op(**{'as': A_DL}, pas=1, z=Z_0, rw='V')                            # what comes back
    op(**{'as': A_IMM}, imm=0, pas=1, z=Z_0, rw='V', pkw=1, pc='F2')
    br('F4', 'NOBQL', 1)
    op(m=M_BQ, imm=1)
    a.call('BQ')
    op(m=M_CPS)
    label('NOBQL')
    # by the feedback's amount, with what the last shift dropped: nothing is lost on average
    op(st=(OUT, I_CP, 8), cs=C_ST, **{'as': A_RF}, ra='V', bs=B_RF, rb='FBA', z=Z_C, rw='P')
    op(**{'as': A_RF}, ra='P', pas=1, z=Z_0, sat=S_M15, **stw(OUT, I_CP, 8), pkw=1, pc='F2', pi=1)
    op(**stw(OUT, I_CP, 8, W_ZERO), pkw=1, pc='F2')
    op(**{'as': A_RF}, ra='P', pas=1, z=Z_0, sh=15, rw='PX')
    op(st=(OUT, I_CP, 48), **{'as': A_ST}, pas=1, z=Z_0, sh=9, rw='AA', **stw(OUT, I_CP, 48, W_ZERO))
    op(cs=C_RF, rb='AA', **{'as': A_RF}, ra='PX', pas=1, z=Z_C, sat=S_S22, rw='V')
    op(sw=(OUTS, 1), m=M_AMPD)
    br('drv', 'ANODRV', 1)
    a.call('DIST')
    label('ANODRV')
    br('F3', 'ANOBQ0')
    op(m=M_BQ, imm=0)
    a.call('BQ')
    label('ANOBQ0')
    br('F1', 'ANOBQ1', 1)
    op(m=M_BQ, imm=1)
    a.call('BQ')
    label('ANOBQ1')
    op(m=M_CPS)
    op(**{'as': A_RF}, ra='V', pas=1, z=Z_0, sat=S_S18, m2=M2_DLW)      # into the delay
    op(sw=(OUTS, 3), **{'as': A_RF}, ra='V', bs=B_FX, **fx(0, 8), z=Z_0, sh=5, **stw(OUT, I_CP, 56))
    br('side', 'ADONE')
    op(**{'as': A_RF}, ra='V', pas=1, z=Z_0, rw='O0')
    a.loop('ASIDE', m=M_SIDE, imm=1)
    label('ADONE')
    op(cs=C_RF, rb='O0', **{'as': A_RF}, ra='V', pas=1, z=Z_C, sh=1, sat=S_S16, **stw(ND, I_IMM, 73))    # its node
    a.next(m=M_DPINC)

    # ------------------------------------------------------------ the output
    # state: the mix (0, 1), and the DC blocker's last input (2, 3) and output (4, 5)
    label('TOOUT', loop=True)           # (three clocks, as between any two units)
    op()
    op()
    jmp('OUTP')
    a.unit('OUTP')
    for s in (0, 1):
        op(st=(OUT, I_IMM, s), **{'as': A_ST}, pas=1, z=Z_0, sh=9, rw='X1', **stw(OUT, I_IMM, s, W_ZERO))
        op(st=(OUT, I_IMM, 56 + s), cs=C_RF, rb='X1', **{'as': A_ST}, pas=1, z=Z_C, sat=S_S22, rw='X1',
           **stw(OUT, I_IMM, 56 + s, W_ZERO))                           # and the amp's, if it was worked
        op(st=(OUT, I_IMM, 2 + s), cs=C_RF, rb='X1', **{'as': A_ST}, pas=1, sub=1, z=Z_C, rw='TT')
        op(**{'as': A_RF}, ra='X1', pas=1, z=Z_0, **stw(OUT, I_IMM, 2 + s))
        op(st=(OUT, I_IMM, 4 + s), **{'as': A_ST}, pas=1, z=Z_0, sh=10, rw='D10')
        a.wait('D10', 'TT', lead=1)
        op(st=(OUT, I_IMM, 4 + s), **{'as': A_ST}, pas=1, z=Z_0)
        op(adj=True, **{'as': A_RF}, ra='D10', pas=1, sub=1, z=Z_ACC)
        op(adj=True, cq=(T_MISC, 1), **{'as': A_RF}, ra='TT', bs=B_CQ, z=Z_ACC, rw='AL', **stw(OUT, I_IMM, 4 + s))
        op(**{'as': A_RF}, ra='AL', pas=1, z=Z_0, sh=10, rw='YL')
        op(sw=(OUTS, 0), **{'as': A_RF}, ra='YL', bs=B_FX, **fx(0, 8), z=Z_0, sh=5, sat=S_S16,
           m2=M2_OUTR if s else M2_OUTL)
    a.loop('IDLE')

    # ------------------------------------------------------------ routines
    # A distortion, of V and into V (4.6), at twice the rate: a half-band filter makes two samples of
    # one, each is driven and shaped, and the same filter makes one of the two. Its taps are the same
    # from both ends, so two samples are added and multiplied by one tap, 15 times
    a.sub('DIST')
    op(m=M_RPINC)
    op(**{'as': A_RF}, ra='V', pas=1, z=Z_0, m2=M2_HW, hk=0)
    for j in range(15):
        op(hist=(0, j), cq=(T_HTAP, j), adj=j > 0, **{'as': A_HPRE}, bs=B_CQ,
           **(dict(cs=C_POW, imm=16, z=Z_C) if j == 0 else dict(z=Z_ACC)), **(dict(sh=17, rw='HA') if j == 14 else {}))
    op(hist=(0, 14), **{'as': A_HQA}, pas=1, z=Z_0, rw='BX')             # the second: the input of 14 samples before
    for src, ring in (('HA', dict(hk=2, hm=1)), ('BX', dict(hk=1))):
        a.wait(src, lead=1)
        op(ct=T_GAIN, cg=1)
        op(adj=True, **{'as': A_RF}, ra=src, bs=B_CQ, z=Z_0, sh=8, m2=M2_XD)
        op(reads=['shp'], **{'as': A_SHAPE}, pas=1, z=Z_0, m2=M2_HW, **ring)
    for j in range(15):
        op(hist=(1, j), cq=(T_HTAP, j), adj=j > 0, **{'as': A_HPRE}, bs=B_CQ,
           **(dict(cs=C_POW, imm=17, z=Z_C) if j == 0 else dict(z=Z_ACC)))
    op(hist=(2, 0, 1), cq=(T_MISC, 3), adj=True, **{'as': A_HQA}, bs=B_CQ, z=Z_ACC)     # the middle tap, a half:
    op(hist=(2, 0, 1), cq=(T_MISC, 3), adj=True, **{'as': A_HQA}, bs=B_CQ, z=Z_ACC, sh=18, rw='V')   # 2^16 twice
    a.ret()

    # A biquad, of V and into V: y = (c0 x + c1 x1 + c2 x2 - c3 y1 - c4 y2) / 2^22, its x and y kept with
    # 8 fraction bits. The five numbers are 24 bits; a product is made in two halves of the x or y
    a.sub('BQ')
    for i in range(5):
        op(sw=(BQS, 2 * i), m=M_FLO)
        op(sw=(BQS, 2 * i + 1), **{'as': A_COEF}, pas=1, z=Z_0, rw='Q%d' % i)
    op(cq=(T_MISC, 2), **{'as': A_RF}, ra='V', bs=B_CQ, z=Z_0, rw='BXF')
    for n, r in enumerate(('BX1', 'BX2', 'BY1', 'BY2')):
        op(st=(OUT, I_CP, 16 + 8 * n), **{'as': A_ST}, pas=1, z=Z_0, rw=r)
    terms = (('Q0', 'BXF', 0), ('Q1', 'BX1', 0), ('Q2', 'BX2', 0), ('Q3', 'BY1', 1), ('Q4', 'BY2', 1))
    a.wait('Q0', 'Q1', 'Q2', 'Q3', 'Q4', 'BXF', 'BX1', 'BX2', 'BY1', 'BY2', lead=1)
    for half, bsel in ((0, B_LO), (1, B_HI)):
        for n, (q, x, neg) in enumerate(terms):
            z = (dict(cs=C_POW, imm=21, z=Z_C) if half == 0 else dict(z=Z_ACC17)) if n == 0 else dict(z=Z_ACC)
            last = dict(sh=5, sat=S_S32, rw='BYY', **stw(OUT, I_CP, 32)) if half and n == 4 else {}
            op(adj=half + n > 0, **{'as': A_RF}, ra=q, bs=bsel, rb=x, sub=neg, **z, **last)
    op(**{'as': A_RF}, ra='BX1', pas=1, z=Z_0, **stw(OUT, I_CP, 24))     # x2 <= x1, x1 <= x, y2 <= y1
    op(**{'as': A_RF}, ra='BXF', pas=1, z=Z_0, **stw(OUT, I_CP, 16))
    op(**{'as': A_RF}, ra='BY1', pas=1, z=Z_0, **stw(OUT, I_CP, 40))
    op(cs=C_POW, imm=7, **{'as': A_RF}, ra='BYY', pas=1, z=Z_C, sh=8, rw='V')
    a.ret()
    return a


def assemble():
    """The steps, assembled until each unit's exits are what the assembly before took them to be."""
    a = program()
    for _ in range(8):
        b = program(a.exits)
        if b.exits == a.exits:
            return b
        a = b
    raise AssertionError('the steps do not settle')


def const_hex():
    tabs = [ATT, FALL, MISC, GAIN, KTAB, C1[:15]]
    out = []
    for t in range(8):
        for i in range(16):
            v = tabs[t][i] if t < len(tabs) and i < len(tabs[t]) else 0
            assert -(1 << 24) <= v < 1 << 25
            out.append('%07x' % (v & 0x1FFFFFF))
    return '\n'.join(out) + '\n'


if __name__ == '__main__':
    if sys.argv[1] == '--fields':
        pos = 0
        for n, w in FIELDS:
            print("    wire %-7s u_%-5s = u[%d%s];" % ('[%d:0]' % (w - 1) if w > 1 else '', n, pos + w - 1,
                                                    ':%d' % pos if w > 1 else ''))
            pos += w
    else:
        a = assemble()
        open(sys.argv[1] + '/fm_synth_ucode.hex', 'w', newline='\n').write(a.hex())
        open(sys.argv[1] + '/fm_synth_const.hex', 'w', newline='\n').write(const_hex())
        open(sys.argv[1] + '/fm_synth_gtab.hex', 'w', newline='\n').write(''.join('%07x\n' % g for g in GTAB))
        open(sys.argv[1] + '/fm_synth_tanh.hex', 'w', newline='\n').write(
            ''.join('%07x\n' % (TANH[i] | (TANH[i + 1] - TANH[i]) << 15) for i in range(256)))
        print("%d steps" % len(a.words))
