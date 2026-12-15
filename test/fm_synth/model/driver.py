"""A small driver for the banks: what a machine's software does to play instruments.

An instrument says what one note of it needs: some envelopes, and some generators that use them.
The driver keeps lists of free notes, envelopes and generators, hands them out when a key goes
down and takes them back after the release. A "mono" instrument keeps its parts between notes
(a bass, a drum, a guitar string). Channels are set up by the tune, not here.

    inst = dict(envs=[adsr, ...],
                gens=[dict(wave=, mult=, level=, env=<index into envs>, dest=<channel 1-8 or 0>,
                           bent_by=(<indexes into gens>), ins=[(<node>, <what>, <amount of 32>)],
                           fb=, det=, pw=, table=, restart=, lfo=)],
                egate={<index into envs>: <node whose being above 0 is that envelope's key>},
                rel=<seconds the parts are kept after the key goes up>,
                moves=(<channels whose filter `mover` moves>), mover=<node>,
                fb_mover=<node that scales the amp's feedback>,
                pitch=<function(seconds since key down, hz) -> hz, written every tick>)

A node here is an index into the instrument's own gens, or ('e', index into its envs), or
('c', channel 1-8), or 'amp'. A generator has three inputs: bent_by and ins share them.

On and off (Driver(s, switch=True)). The core works only the parts that are on (a bit each, from
0x300), and a part that is on takes time whether it sounds or not, so the driver keeps on only the
parts in use:
  - the envelopes and generators it has handed out. One given back is silenced at once and
    switched off a tick later: by then its node is 0 and its envelope has seen its key up
  - a channel while a generator that is on is heard in it or a channel that is on feeds it, and
    HOLD seconds after (its filter rings out); the tune can pin others with `keep`
  - the amp while a channel that is on goes to it or its feedback is not 0, and AMP_HOLD seconds
    after (long enough to fill the longest delay with silence)
A change is one word written, so the core never sees it half done.
"""
import bisect

from fm3_model import A_NOTE, A_ENV, A_GEN, A_CH, A_OUT, A_ON, AMP, G, E, C, tap
from demo import freq_words

LFO_NOTE = 15                      # a note no key plays: its frequency is the speed of slow wobbles
HOLD, AMP_HOLD = 0.3, 1.5


class Driver:
    def __init__(self, s, switch=False):
        self.s = s
        self.free_n, self.free_e, self.free_g = list(range(15)), list(range(32)), list(range(32))
        self.live, self.mono = [], {}
        self.dropped, self.most = 0, 0
        self.switch = switch
        self.now = 0.0
        self.on_e, self.on_g = set(), set()         # the envelopes and generators that are on
        self.late = []                              # given back: off at the next tick
        self.keep = set()                           # channels (1-8) the tune wants on whatever
        self.fed = [-1e9] * 8                       # when each channel last had a use
        self.amp_fed = -1e9
        self.words = None                           # the on bits as last written
        self.most_on, self.changes = 0, 0
        self._relist()

    def _relist(self):
        """Writes the on bits again where they have changed."""
        if not self.switch:
            return
        r, t = self.s.ram, self.now
        for i in self.on_g:
            c = ((r[A_GEN + 8 * i + 3] >> 9) & 15) - 1
            if 0 <= c < 8:
                self.fed[c] = t
        for c in self.keep:
            self.fed[c - 1] = t
        for _ in range(8):                          # what a channel that is on feeds is on too
            for c in range(8):
                if t - self.fed[c] <= HOLD:
                    for x in ((r[A_CH + 8 * c] >> 8) & 15, r[A_CH + 8 * c + 6] & 15):
                        if 1 <= x <= 8:
                            self.fed[x - 1] = t
        chans = [c for c in range(8) if t - self.fed[c] <= HOLD]
        if r[A_OUT + 4] or any(r[A_CH + 8 * c] & 2 for c in chans):
            self.amp_fed = t
        amp = t - self.amp_fed <= AMP_HOLD
        e, g = sum(1 << i for i in self.on_e), sum(1 << i for i in self.on_g)
        w = [e & 0xFFFF, e >> 16, g & 0xFFFF, g >> 16, sum(1 << c for c in chans) | amp << 8]
        for k, x in enumerate(w):
            if self.words is None or self.words[k] != x:
                self.s.write(A_ON + k, x)
                self.changes += 1
        self.most_on = max(self.most_on, len(self.on_e) + len(self.on_g) + len(chans) + amp)
        self.words = w

    def freq(self, n, hz):
        lo, hi = freq_words(hz)
        self.s.write(A_NOTE + 2 * n, lo)
        self.s.write(A_NOTE + 2 * n + 1, hi)

    def _take(self, inst, vel):
        if not self.free_n or len(self.free_e) < len(inst['envs']) or len(self.free_g) < len(inst['gens']):
            return None
        s = self.s
        n = self.free_n.pop(0)
        es = [self.free_e.pop(0) for _ in inst['envs']]
        gs = [self.free_g.pop(0) for _ in inst['gens']]
        def node(x):
            if x == 'amp':
                return AMP
            if isinstance(x, tuple):
                return E(es[x[1]]) if x[0] == 'e' else C(x[1])
            return G(gs[x])
        egate = inst.get('egate', {})
        for k, (e, adsr) in enumerate(zip(es, inst['envs'])):
            s.write(A_ENV + 2 * e, adsr)
            s.write(A_ENV + 2 * e + 1, n | (node(egate[k]) << 4 if k in egate else 0))
        for i, g in zip(gs, inst['gens']):
            b = A_GEN + 8 * i
            dest = g.get('dest', 0)
            src = [tap(node(k)) for k in g.get('bent_by', ())]
            src += [tap(node(x), what, amt) for x, what, amt in g.get('ins', ())] + [0, 0, 0]
            level = g['level'] if not dest else max(1, min(255, round(g['level'] * vel)))
            s.write(b, g['wave'] | g.get('mult', 1) << 3 | g.get('restart', 1) << 9 | g.get('fb', 0) << 10)
            s.write(b + 1, g.get('pw', 2048) | g.get('table', 0) << 12)
            s.write(b + 2, level | (g.get('det', 0) & 0xFF) << 8)
            s.write(b + 3, (LFO_NOTE if g.get('lfo') else n) | es[g['env']] << 4 | dest << 9)
            s.write(b + 4, src[0])
            s.write(b + 5, src[1])
            s.write(b + 6, src[2])
        for c in inst.get('moves', ()):
            s.write(A_CH + 8 * (c - 1) + 5, node(inst['mover']))
        if 'fb_mover' in inst:
            s.write(A_OUT + 6, node(inst['fb_mover']))
        self.most = max(self.most, 32 - len(self.free_g))
        self.on_e.update(es)
        self.on_g.update(gs)
        self._relist()
        return dict(inst=inst, n=n, es=es, gs=gs)

    def _give(self, a):
        if 'fb_mover' in a['inst']:
            self.s.write(A_OUT + 6, 0)
        for i in a['gs']:
            self.s.write(A_GEN + 8 * i + 2, 0)
            self.s.write(A_GEN + 8 * i + 3, 0)
            self.s.write(A_GEN + 8 * i + 4, 0)
            self.s.write(A_GEN + 8 * i + 5, 0)
            self.s.write(A_GEN + 8 * i + 6, 0)
            bisect.insort(self.free_g, i)
            self.late.append(('g', i))
        for e in a['es']:
            # a node as its key dropped. Its note kept; or, where it is to be switched off, a note no
            # key plays: left with its key down it would not see the next key go down
            self.s.write(A_ENV + 2 * e + 1, LFO_NOTE if self.switch else a['n'])
            bisect.insort(self.free_e, e)
            self.late.append(('e', e))
        bisect.insort(self.free_n, a['n'])
        self.s.gate &= ~(1 << a['n'])

    def on(self, t, inst, hz, dur, vel=1.0, key=None):
        """key: for a mono instrument, a name for its one set of parts."""
        self.now = t
        if key is not None:
            a = self.mono.get(key)
            if a is None:
                a = self._take(inst, vel)
                if a is None:
                    self.dropped += 1
                    return
                self.mono[key] = a
            bit = 1 << a['n']
            again = bool(self.s.gate & bit)         # still down from the note before: let it up for a block
            self.s.gate = (self.s.gate & ~bit) if again else (self.s.gate | bit)
            a.update(hz=hz, t_on=t, t_off=t + dur, off=False, regate=again)
            self.freq(a['n'], hz)
            return
        a = self._take(inst, vel)
        if a is None:
            self.dropped += 1
            return
        a.update(hz=hz, t_on=t, t_off=t + dur, t_free=t + dur + inst.get('rel', 0.3), off=False)
        self.freq(a['n'], hz)
        self.s.gate |= 1 << a['n']
        self.live.append(a)

    def drop(self, *keys):
        """Give back mono instruments' parts (all of them with no keys named)."""
        for k in (keys or list(self.mono)):
            if k in self.mono:
                self._give(self.mono.pop(k))

    def tick(self, t):
        """Once a block: releases, frees, the instruments' own pitch movement."""
        self.now = t
        for kind, i in self.late:                   # given back a tick ago, and not taken again since
            if kind == 'e' and i in self.free_e:
                self.on_e.discard(i)
            if kind == 'g' and i in self.free_g:
                self.on_g.discard(i)
        self.late = []
        self._tick(t)
        self._relist()

    def _tick(self, t):
        for a in list(self.mono.values()):
            if a.get('regate'):                 # the gate was dropped for a block; raise it again
                a['regate'] = False
                self.s.gate |= 1 << a['n']
            elif not a['off'] and t >= a['t_off']:
                a['off'] = True
                self.s.gate &= ~(1 << a['n'])
            f = a['inst'].get('pitch')
            if f and t - a['t_on'] < 2.5:
                self.freq(a['n'], f(t - a['t_on'], a['hz']))
        for a in list(self.live):
            if not a['off'] and t >= a['t_off']:
                a['off'] = True
                self.s.gate &= ~(1 << a['n'])
            if t >= a['t_free']:
                self.live.remove(a)
                self._give(a)
                continue
            f = a['inst'].get('pitch')
            if f:
                self.freq(a['n'], f(t - a['t_on'], a['hz']))
