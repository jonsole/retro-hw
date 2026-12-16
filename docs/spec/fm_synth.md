# FM synthesiser (fm_synth)

Status: **draft**, revision 0, for review (December 2026). This is the bank design: Jon chose its parts and its structure by ear from the listening model on 13 December 2026 (S1). `test/fm_synth/model/fm3_model.py` is this spec in Python and makes the sounds it was judged by. `rtl/fm_synth.v` has all of it, as a small engine (S28) that works only the parts software has switched on (2.5, S29), and matches the model sample for sample; sections 3 to 5 are not yet brought up to that engine. The spec is locked only when both machines have heard it and agreed it.

The synthesiser makes sound from numbers, with no sample memory. No voice is built into it. It has four banks of parts, and a sound is made by telling each part which others to use. Every part with an output is a **node**, and an input of any part can name any node (14 December 2026):

| Bank | How many | Each has | Each picks |
|------|----------|----------|------------|
| Notes | 16 | A pitch and a key-down | Nothing |
| Envelopes | 32 | Attack, decay, sustain, release | The note whose key starts it, or a node that does |
| Tone generators | 32 | A wave, a level, a multiple of its note's pitch | Its note; its envelope; three inputs, each a node that bends its wave, moves its pitch or moves its level; the channel it is heard in, or none |
| Channels | 8 | Distortion, then a filter, then volume | The node that moves its filter; the amp, the clean path or another channel; a second channel to send to |

A tone generator is heard, or bends another generator (FM, as in the Yamaha OPL and OPN chips), or moves another's pitch or level (vibrato, tremolo), or moves a channel's filter. An envelope or a channel's output can do the same. An instrument takes as many generators as it needs: one for a hi-hat, six for a piano. The channels are mixed along two paths. Channels sent to **the amp** are mixed, distorted together and passed through two biquads that software sets (a speaker cabinet, a tone control), and the amp's output can come back into its input after a delay (an echo, a plucked string, a guitar's howl). The other channels are mixed clean. The two are added and a master volume follows.

The core has no bus, and as it comes no memory port: two build options give it one, to keep its feedback delay or its wavetables in the machine's memory (2.6). The machine's wrapper decodes its registers onto a small write port, drives the notes' gates, and feeds the output to its DACs ([sigma_delta2](sigma_delta2.md)) or to HDMI audio. It sits beside [audio_engine](audio_engine.md), which plays samples; a machine can have both and add their outputs.

## 1. Summary

| Item | Value |
|------|-------|
| Notes | `NN`, to 16: a 24-bit frequency and a gate each |
| Envelopes | `NE`, to 32: attack, decay, sustain, release, 4-bit rates |
| Tone generators | `NG`, to 32, worked one at a time on one multiplier |
| Waves | Sine, sawtooth, triangle, pulse (12-bit width), noise, one of `NT` wavetables that software writes, or steady (the envelope alone) |
| A generator's inputs | Three, and itself. Each names any node and bends the wave (FM), moves the pitch or moves the level; any layout, rings included |
| Nodes | The 32 generators, the 32 envelopes, the 8 channels' outputs and the amp's: any of them can be named by a generator's input, an envelope's key, a channel's cutoff or the amp's feedback |
| Sync, ring | Per generator, from the generator before it in the bank, as the SID's |
| Channels | `NC`, to 8: distortion, a filter, left and right volume |
| Distortion | Soft clip, hard clip, fold or asymmetric clip, a drive of 1 to 32; worked at twice the sample rate |
| Filter | 2-pole state variable, 11-bit cutoff, 4-bit resonance, low, band and high-pass mixed with 4-bit gains; the cutoff moved by a node |
| Channel to channel | A channel's output can go into another channel in place of the mix, and can be sent to another, or to itself, by an amount |
| The amp | For the channels that choose it: one distortion on their mix, two biquads with coefficients from software, a feedback loop with a delay of up to 0.34 s |
| Output | One signed 16-bit stereo sample every `rate` clocks; a master volume |
| Memory | None of the machine's by default: the sine is a ROM; the settings, wavetables and feedback delay are RAM in the core. With `DLMEM` the delay, and with `WTMEM` the wavetables, are in the machine's memory through one port on its scheduler |
| Not in the core | The registers' bus and layout, note tables, which parts make an instrument, bends and slides of pitch, the gates' source, the DACs |

## 2. Ports

All inputs are sampled on the rising edge of `clk`. "Strobe" means high for one clock.

### 2.1 Clock, rate and gates

| Name | Dir | Width | Meaning | Timing |
|------|-----|-------|---------|--------|
| `clk` | in | 1 | The clock | |
| `rst` | in | 1 | Reset: every envelope at 0 and released, the filters', biquads' and distortions' state cleared, output 0. The settings, wavetables and delay are not changed (4.10) | Synchronous |
| `rate` | in | 16 | Clocks per output sample; 0 is 65 536. No floor: a rate shorter than the engine's work makes each sample begin as the one before ends (4.9) | Level; used when each output sample starts |
| `gate` | in | `NN` | Bit n: note n's key is down. Going down starts the attack of the envelopes that picked note n; going up starts their release | Level; seen once an output sample |

### 2.2 Settings

Settings are 16-bit words in a RAM in the core, written through one port and read back with `RDBACK`. The addresses are in 2.5.

| Name | Dir | Width | Meaning | Timing |
|------|-----|-------|---------|--------|
| `set_we` | in | 1 | Write `set_d` to the word at `set_a` | Strobe |
| `set_a` | in | 10 | The word's address | With `set_we` |
| `set_d` | in | 16 | The value | With `set_we` |
| `set_be` | in | 2 | Bit 0 writes bits 7–0, bit 1 bits 15–8 | With `set_we` |
| `rb_re` | in | 1 | With `RDBACK`: read the word at `rb_a` | Strobe |
| `rb_a` | in | 10 | The address to read | With `rb_re` |
| `rb_q` | out | 16 | With `RDBACK`: that word, in the clock after `rb_re` exactly, held until the next read or `rst`, which clears it. Without: 0 | Register |

A write may come at any time and is used from the next time the engine reads that word, so an instrument's words written in a row may be taken half way: write them while its notes' gates are low, or accept the change at the next sample.

### 2.3 Wavetables

| Name | Dir | Width | Meaning | Timing |
|------|-----|-------|---------|--------|
| `wt_we` | in | 1 | Write `wt_d` to sample `wt_a[7:0]` of table `wt_a[11:8]` | Strobe |
| `wt_a` | in | 12 | The table and the sample | With `wt_we` |
| `wt_d` | in | 16 | The sample, signed | With `wt_we` |

A table is one cycle of a wave, 256 samples. A write may come at any time and is heard from the next output sample. The tables cannot be read back.

### 2.4 Output

| Name | Dir | Width | Meaning | Timing |
|------|-----|-------|---------|--------|
| `out_l`, `out_r` | out | 16 each | The last output sample, signed | Registers |
| `out_v` | out | 1 | `out_l` and `out_r` are new | Strobe |

### 2.5 Words

Parts are numbered from 0. A field that picks a channel holds its number plus 1, and 0 for none. A field that picks a **node** is 7 bits:

| Node | Is | Its value, 16 bits signed |
|------|----|---------------------------|
| 0 | None | 0 |
| 1 to 32 | Generator 0 to 31 | Its `y` |
| 33 to 64 | Envelope 0 to 31 | The top 15 bits of its `env`: 0 to 32 767 |
| 65 to 72 | Channel 0 to 7 | Its result after the filter, before `NEXT`, `SEND` and the volumes, saturated to 16 bits |
| 73 | The amp | The mean of its left and right outputs, saturated to 16 bits |
| 74 to 127 | None | 0 |

**Notes**, two words each at 0x000 + 2n:

| Word | Name | Bits | Meaning |
|------|------|------|---------|
| 0 | FREQ_LO | 15–0 | The note's frequency, low half |
| 1 | FREQ_HI | 7–0 | High half. `FREQ` is 24 bits: phase steps of 2^-24 of a cycle a sample, so 48 kHz gives 0.0029 Hz a step |

**Envelopes**, two words each at 0x040 + 2e:

| Word | Name | Bits | Meaning |
|------|------|------|---------|
| 0 | ADSR | 3–0 `AR`, 7–4 `DR`, 11–8 `SL`, 15–12 `RR` | The envelope (4.4) |
| 1 | ENOTE | 3–0 `NOTE` | The note whose gate is its key |
| | | 10–4 `GSRC` | A node: with one named, its key is down while that node's value is above 0, and the note's gate is not used (4.4) |

**Tone generators**, eight words each at 0x100 + 8i, seven used:

| Word | Name | Bits | Meaning |
|------|------|------|---------|
| 0 | GA | 2–0 `WAVE` | 0 sine, 1 sawtooth, 2 triangle, 3 pulse, 4 noise, 5 wavetable, 6 steady; 7 acts as 0 |
| | | 6–3 `MULT` | Frequency multiplier of its note's: 0 is 0.5, then 1 to 15 |
| | | 7 `SYNC` | Phase set to 0 when generator i − 1 wraps (4.3) |
| | | 8 `RING` | Triangle inverted while generator i − 1 is in its second half (4.3) |
| | | 9 `RESTART` | Phase set to 0 when its envelope's key goes down |
| | | 12–10 `FB` | It bends itself: 0 not at all, 1 to 7 more |
| 1 | GB | 11–0 `PW` | Pulse width: high while the phase's top 12 bits are below it |
| | | 15–12 `TABLE` | The wavetable, for `WAVE` 5 |
| 2 | GC | 7–0 `LEVEL` | Its level, 0 to 255 of 256. For a generator that another part takes as an input, how far it moves that part, with the input's own amount |
| | | 15–8 `DETUNE` | Signed: its frequency × (1 + `DETUNE` / 4096), so ±3 %, about ±50 cents |
| 3 | GD | 3–0 `NOTE` | The note its pitch comes from |
| | | 8–4 `ENV` | Its envelope |
| | | 12–9 `DEST` | The channel it is heard in, 1 to 8; 0: not heard |
| 4, 5, 6 | GE, GF, GG | 6–0 `SRC` | Inputs A, B and C, alike: the node it takes |
| | | 8–7 `WHAT` | What the input does: 0 bends the wave, 1 moves the pitch, 2 moves the level about full, 3 multiplies the level (4.2) |
| | | 15–9 `AMT` | Signed: how much of the node, of 32 (−2 to nearly 2) |

**Channels**, eight words each at 0x200 + 8c, seven used:

| Word | Name | Bits | Meaning |
|------|------|------|---------|
| 0 | CCTRL | 0 `FILT` | The channel's sound goes through its filter |
| | | 1 `AMP` | It goes to the amp, not to the clean path (4.8) |
| | | 3–2 `SHAPE` | Its distortion: 0 soft clip, 1 hard clip, 2 fold, 3 asymmetric clip (4.6) |
| | | 7–4 `DRIVE` | 0 no distortion; 1 to 15 a gain of 2^(`DRIVE`/3), 1.26 to 32 |
| | | 11–8 `NEXT` | 0: to the amp or the clean path. 1 to 8: into that channel instead |
| 1 | VOL | 6–0, 14–8 | Left volume, right volume: 0 to 64; above 64 acts as 64 |
| 2 | FMIX | 3–0 `LPG`, 7–4 `BPG`, 11–8 `HPG` | Gains of the filter's three outputs in its mix, 0 to 15 of 16 |
| 3 | FCUT | 10–0 | The cutoff, 30 Hz to 12 kHz in 2,048 steps |
| 4 | FRES | 3–0 `RES` | Resonance, 0 none to 15 near self-oscillation |
| | | 15–8 `FAMT` | Signed: how far the `FSRC` node moves the cutoff |
| 5 | FSRC | 6–0 | The node that moves the cutoff |
| 6 | CSEND | 3–0 `SEND` | A channel this one's output goes into as well, 1 to 8, itself allowed; 0: none |
| | | 15–8 `SAMT` | Signed: how much of it, of 128 |

**The output:**

| Address | Name | Bits | Meaning |
|---------|------|------|---------|
| 0x280 | MVOL | 7–0 | Master volume: 32 is a gain of 1, 255 nearly 8 |
| 0x281 | MDIST | 1–0 `SHAPE`, 7–4 `DRIVE` | The amp's distortion, as a channel's |
| 0x282 | MCTRL | 0 `BQ0`, 1 `BQ1` | Biquad 0, biquad 1 in use; else passed by |
| | | 2 `BQ1FB` | Biquad 1 is in the amp's feedback loop, not after biquad 0 (4.8) |
| | | 3 | Not used |
| 0x283 | AMPVOL | 7–0 | The amp's level in the mix: 32 is a gain of 1 |
| 0x284 | FBAMT | 15–0 | Signed: how much of the amp's output comes back into its input, of 32 768. 0: no feedback |
| 0x285 | FBDLY | 13–0 | How long that takes, in samples: 1 to 16,383 (0.02 ms to 0.34 s at 48 kHz); 0 acts as 1 |
| 0x286 | FBSRC | 6–0 | The node that scales the feedback; 0: `FBAMT` as it is (4.8) |
| 0x290 + 10k | BQ | | Biquad k (0 or 1): `b0`, `b1`, `b2`, `a1`, `a2` in that order, each 24 bits signed in 2.22 fixed point, low word then high word (bits 7–0) |

**On and off.** A bit a part: 1, and the part is worked each sample; 0, and it is not, takes no time and keeps what it has, and what is sent to a channel or to the amp that is 0 is lost (S29). Configured, every one is 1.

| Address | Name | Bits | Meaning |
|---------|------|------|---------|
| 0x300, 0x301 | ENVON_LO, ENVON_HI | 15–0 each | The envelopes: envelope e is bit e of the two words together, the low word first |
| 0x302, 0x303 | GENON_LO, GENON_HI | 15–0 each | The generators, the same way |
| 0x304 | CHANON | 7–0 | The channels: channel c is bit c |
| | | 8 | The amp |

### 2.6 Memory (with `DLMEM` or `WTMEM`)

One requester on the scheduler, as the blitter's port. Without `DLMEM` and `WTMEM` the port is not used: `mem_req` is 0.

| Name | Dir | Width | Meaning |
|------|-----|-------|---------|
| `mem_req` | out | 1 | An access is wanted; held until `mem_ack` |
| `mem_we` | out | 1 | It is a write (the delay only) |
| `mem_addr` | out | `AW` | Its word address |
| `mem_wdata` | out | 16 | The word to write, a number in the machine's own byte order |
| `mem_ack` | in | 1 | The access is taken |
| `mem_rvalid` | in | 1 | A read's word is on `mem_rdata`, a clock or more after `mem_ack`; in order |
| `mem_rdata` | in | 16 | The word, a number in the machine's own byte order |

Two more words of the output's settings say where:

| Address | Name | Bits | Meaning |
|---------|------|------|---------|
| 0x287, 0x288 | DLBASE | `AW` | With `DLMEM`: the word address of the delay's memory, low word then high. It takes 2 × 2^`DLEN` words |
| 0x289, 0x28A | WTBASE | `AW` | With `WTMEM`: the word address of table 0. Table t is 256 words from `WTBASE` + 256 × t |

## 3. Parameters

| Name | Default | Meaning |
|------|---------|---------|
| `NN` | 16 | Notes, 1 to 16 |
| `NE` | 32 | Envelopes, 1 to 32 |
| `NG` | 32 | Tone generators, 1 to 32 |
| `NC` | 8 | Channels, 1 to 8 |
| `RDBACK` | 1 | 0: no read port (`rb_q` is 0) |
| `NOISE` | 1 | 0: no noise wave (acts as 0) and no shift registers |
| `NT` | 16 | Wavetables: 16, 8, 4, or 0 for none (`WAVE` 5 then acts as 0, and there is no table RAM) |
| `WTMEM` | 0 | 1: the wavetables are in the machine's memory (2.6, 4.11): no table RAM in the core, and `wt_we` does nothing |
| `OS` | 2 | The distortions' rate: 2, at twice the sample rate (4.6); 1, at the sample rate, smaller and quicker but it aliases |
| `DLEN` | 14 | The amp's feedback delay is 2^`DLEN` samples of 18 bits, left and right; 0 for no feedback loop and no RAM. With `DLMEM`, to 16 |
| `DLMEM` | 0 | 1: the delay is in the machine's memory (2.6, 4.11): no delay RAM in the core, 16 bits a sample |
| `AW` | 21 | With `DLMEM` or `WTMEM`: the memory's word address width, 16 to 23 |

A field that picks a part beyond the build's count picks none.

## 4. Behaviour

### 4.1 An output sample

Every `rate` clocks the engine makes one output sample, in this order:

1. The gates are sampled.
2. Each envelope, 0 first, finds whether its key is down (its note's gate, or its `GSRC` node), starts an attack or a release if that has changed since the sample before, and takes one step (4.4).
3. Each generator, 0 first, makes its output `y` (4.2, 4.3, 4.5) and adds it to the input of its `DEST` channel.
4. Each channel, 0 first: its input (the generators heard in it and what other channels put into it, saturated to 22 bits) goes through its distortion (4.6) and, with `FILT`, its filter (4.7). The result is sent to its `SEND` channel by `SAMT`, and goes into its `NEXT` channel or, by its two volumes, to the amp's or the clean path's left and right sums.
5. The amp works once on each side (4.8).
6. Clean and amp are added, go through a DC blocker and the master volume, are saturated to 16 bits and are `out_l` and `out_r`; `out_v` strobes.

Because the parts are worked in order (envelopes, generators, channels, the amp, and by number within each), what a part takes from a node worked before it is this sample's, and what it takes from itself or a node worked after it is the sample before's. A generator that takes a channel's output, or an envelope whose key is a generator, is always a sample late. So a generator bent by an earlier one is bent at once, and one in a ring, or bending itself, hears a sample late; a channel that feeds a later one is heard through it in the same sample, and one that feeds itself or an earlier one comes round a sample late.

One generator at full level through a channel at full volume uses an eighth of the output range at a master volume of 32. A channel's input is saturated to 22 bits signed, 64 generators' worth: without that, channels that feed each other at full gain with no filter between (`NEXT` in a ring) grow without end. What waits for a channel is 26 bits and the two mixes 32, so nothing else wraps.

### 4.2 A tone generator

Generator i, with its phase `P` (24 bits) and output `y` (16 bits signed) kept between samples:

```
f0     = (FREQ[NOTE] × (MULT = 0 ? 1 : 2 × MULT)) >> 1
f      = (f0 + ((f0 × DETUNE) >> 12)) mod 2^24
in     = (node[SRC] × AMT) >> 5               for each of the three inputs with a SRC
bend   = the sum of the inputs with WHAT 0;   pm = of those with WHAT 1;   lv = of those with WHAT 2
if pm ≠ 0:  f = clamp(f + ((f[23:8] × pm) >> 7), 0, 2^24 − 1)
if RESTART and its envelope's key went down in this sample:  P = 0
P_new  = (P + f) mod 2^24;   wrap = carry out of that add
m      = bend + (FB ? (y1 + y2) >> (8 − FB) : 0)                    4.5
ph     = (P_new[23:8] + (m × 4)) mod 2^16
w      = wave(WAVE, ph, PW, TABLE)            (4.3)
g      = (env[ENV] × LEVEL) >> 8               the envelope's top 16 bits (4.4)
y      = (w × g) >> 16
if lv ≠ 0:                  y = (y × clamp(32768 + lv, 0, 65535)) >> 15
for each input with WHAT 3: y = (y × in) >> 15
if either:                  y = sat16(y)
```

What an input does, for a node at full scale (±32 767) and `AMT` 32:

| WHAT | Does | At full scale |
|------|------|---------------|
| 0 bend | Moves the phase: FM | ±2 cycles |
| 1 pitch | Scales the frequency by 1 + in / 32 768 | Up an octave, or down to nothing. Vibrato of half a semitone is a hundredth of that |
| 2 level, about full | Scales `y` by 1 + in / 32 768: tremolo | Silence to twice |
| 3 level, times | Multiplies `y` by in / 32 768: a second envelope, or a ring modulator | `y`, or `y` upside down |

Bending with a slow node shifts the phase and does not change the pitch: a vibrato is `WHAT` 1.

A generator's pitch and its envelope's key are picked apart, so a generator can take its pitch from a note that no key plays: a note set to 4 Hz makes a slow wobble for a filter, one set to a fixed tone a drum's body or a formant.

### 4.3 Waves, sync and ring

`ph` is the 16-bit phase, 0 to 65 535 a cycle. Each result is 16 bits signed.

| WAVE | Result |
|------|--------|
| 0 sine | A quarter-wave ROM of 1,024 entries of 15 bits, `round(32767 × sin((i + 0.5) × π / 2048))`, at `ph[13:4]`, run backwards in the second and fourth quarters (`ph[14]`) and negated in the second half (`ph[15]`). No interpolation |
| 1 sawtooth | `ph` − 32 768 |
| 2 triangle | `t` = `ph[14:0]` × 2; (`ph[15]` ? 65 535 − `t` : `t`) − 32 768; then −w − 1 while `RING` is set and generator i − 1's phase bit 23 is 1 |
| 3 pulse | +32 767 if `ph[15:4]` < `PW`, else −32 768 |
| 4 noise | The top 16 bits of the generator's 23-bit shift register as signed; the register steps on a rise of `P_new[19]`, taking a new bit 0 of bit 22 xor bit 17, as the SID's. After reset, generator i's is `SEED[i]` (below). Its rate follows the generator's frequency, 16 steps a cycle: high for a hiss, low for a rumble |
| 5 wavetable | Between two samples of table `TABLE`: `a` = sample `ph[15:8]`, `b` = the next (sample 0 after 255); `a + (((b − a) × ph[7:0]) >> 8)` |
| 6 steady | 32 767: `y` is the envelope and level alone. For a generator that moves a filter: a sweep |

- **Noise seeds.** `SEED[i]` = (((i + 1) × 0x9E3779B1) >> 9) mod 2^23, and 1 if that is 0. So no two generators make the same noise, and none starts in the register's run of ones, which takes 23 steps to leave: at ten steps a second, two seconds.
- **Sync.** With `SYNC`, if generator i − 1 wrapped in this sample, `P_new` is set to 0 before `ph` is made. For generator 0 it is generator `NG` − 1, whose wrap is the one from the sample before.
- **Ring.** Uses generator i − 1's `P_new[23]`; for generator 0, generator `NG` − 1's of the sample before.

### 4.4 Envelope

Each envelope has an `env` of 24 bits (its top 16 are used, 0 to 65 535 for silence to full) and a state: attack, decay, sustain or release. Once an output sample:

```
attack:   env += ATT[AR];  at 2^24 − 1 or over: env = 2^24 − 1, state = decay.   AR 0: no change
decay:    tgt = (SL × 4369) << 8
          env −= max(1, ((env − tgt) × FALL[DR]) >> 24);  at tgt or under: env = tgt, state = sustain.   DR 0: no change
sustain:  no change
release:  env −= max(1, (env × FALL[RR]) >> 24), not below 0.   RR 0: no change

ATT[r]  = max(1, round(2^24 / (48 000 × 8 / 1.8^(r − 1))))           r = 1 to 15: 8 s down to 2 ms
FALL[r] = max(1, round((1 − exp(−1 / (48 000 × 3 / 1.64^(r − 1)))) × 2^24))   a time constant of 3 s down to 3 ms
```

An envelope's key is its note's gate, or with a `GSRC` whether that node's value is above 0. Each envelope keeps what its key was in the sample before. A key that has gone down starts the attack from the present `env`, so a note started in a release does not click. A key that has gone up starts the release in any state. With a slow pulse or sine generator as its key an envelope repeats by itself: a chopped chord, a tremolo of any shape, a rhythm. If that generator has an envelope of its own on the note, the repeats stop when the note's key goes up. Attack is a straight line; decay and release are exponential. The tables are for 48 kHz: at another sample rate the times change in proportion. Several generators may use one envelope.

### 4.5 A generator's job: heard, or moving other parts

A generator does whatever other parts pick it for, and may do several things at once:

- **Heard.** Its `DEST` is a channel: its `y` is added to that channel's input.
- **Bending.** Another generator names it in an input with `WHAT` 0: its `y` moves that generator's phase. A generator that only bends has `DEST` 0. The layouts of the Yamaha chips are particular settings: a chain is each generator naming the one before it, two pairs is generators 1 and 3 naming 0 and 2. Two generators that name each other, or three in a ring, give tones from rich to wild as their levels rise; a ring cannot run away, since each `y` is held by its own level.
- **Bending itself.** With `FB`, its last two outputs `y1` and `y2` are added into its own `m`. A sine fed back grows towards a sawtooth and then towards noise.
- **Moving pitch or level.** Named in an input with `WHAT` 1, 2 or 3. A slow sine at a small level into the pitch is vibrato, and with an envelope of its own it comes in late; into the level, tremolo. Slow noise into either is randomness: a new value 16 times a cycle of the noise generator's frequency, held between.
- **Moving a filter.** A channel names it in `FSRC`: its `y` moves that channel's cutoff (4.7). From a slow note, a wobble; at a note's pitch, a growl.

Envelopes and channels are nodes too:

- **An envelope** named in `FSRC` sweeps the filter with no generator spent on it (the steady wave is no longer needed for that); in a generator's input with `WHAT` 3 it is a second envelope on that generator; in `FBSRC` it swells the amp's feedback.
- **A channel's output** named in a generator's input bends that generator with a filtered sound. A generator heard in a channel and bent by that channel's output is bending itself through the filter: its tone changes as the filter moves. This loop is a sample and the filter's delay long, and at a high `AMT` with the filter open it breaks into noise at several kHz (S22).

An instrument is the parts software gives it: its notes, and for each note some generators and envelopes, heard in one or more channels.

### 4.6 Distortion

The same block does each channel's (CCTRL) and the amp's (MDIST). `x` is signed and of any width; with `DRIVE` 0 it passes unchanged and is not delayed. Otherwise it is multiplied by the gain, 2^(`DRIVE`/3) in 8.8 fixed point (a table of 15), and shaped:

```
x  = (x × GAIN[DRIVE]) >> 8                                   GAIN[d] = round(256 × 2^(d / 3))
soft: y = sign(x) × interp(TANH, |x| >> 9, |x| & 511)         TANH[i] = round(32767 × tanh(i / 64)), i = 0 to 256; at 256 and over, TANH[256]
hard: y = clamp(x, −32768, 32767)
fold: u = (x + 32768) mod 131072;  if u ≥ 65536: u = 131071 − u;  y = u − 32768
asym: soft for x ≥ 0; for x < 0, y = max(x, −16384)
```

Soft clip is smooth overdrive; hard clip is fuzz; fold reflects a signal that passes full scale back down and gets brighter the harder it is driven; asymmetric clip squashes the two halves differently, which adds the even harmonics and a DC offset (the output's DC blocker takes that out).

**Twice the rate (`OS` 2).** A clipped wave has harmonics far above the audible band, and at 48 kHz those above 24 kHz come back down as tones that are not in tune with the note. With `OS` 2 each distortion works at twice the sample rate: its input is raised to 96 kHz through a half-band low-pass (59 taps, every second one 0: 15 multiplies and the centre tap; it passes to 20.5 kHz and stops from 27.5 kHz by 62 dB), the gain and shape are applied to both samples, and the same filter brings the result back to 48 kHz. The result is **not** saturated to 16 bits there: a band-limited clipped wave overshoots full scale by up to about a tenth, and clipping that overshoot at 48 kHz brings the aliasing back (S8). It is up to 17 bits, which what follows has room for. A distortion with a `DRIVE` delays its signal by 29 samples (0.6 ms).

### 4.7 A channel's filter

With `FILT` the channel's distorted input goes through its filter: the trapezoidal state variable filter, stable up to the Nyquist rate, so a cutoff moved every sample never breaks it.

```
cut = clamp(FCUT + ((node[FSRC] × FAMT) >> 11), 0, 2047)
g   = gtab[cut]                                            0.24 fixed point, 25 bits
k   = ktab[RES]                                            2.14 fixed point, 16 bits
d   = 2^24 + ((g × (g + (k << 10))) >> 24)                 1 + g(g + k), 3.24
a1  = (2^48 + (d >> 1)) / d                                0.24: a division
a2  = (g × a1 + 2^23) >> 24
xf  = x << 8                                               the state has 8 fraction bits
v3  = xf − ic2
v1  = (a1 × ic1 + a2 × v3 + 2^23) >> 24                    band-pass
v2  = ic2 + ((g × v1 + 2^23) >> 24)                        low-pass
ic1 = sat32(2 × v1 − ic1);   ic2 = sat32(2 × v2 − ic2)
hp  = xf − ((k × v1 + 2^13) >> 14) − v2                    high-pass
y   = sat16((LPG × v2 + BPG × v1 + HPG × hp + 2^11) >> 12)
```

The tables: `gtab[c]` = round(2^24 × tan(π × 30 × 400^(c/2047) / 48 000)), and `ktab[r]` = round(2^15 × 0.5^(r/3)). `gtab` is worked out for 48 kHz. The state `ic1`, `ic2` is 32 bits signed, 24 whole and 8 fraction, and saturates. Low-pass is `LPG` 15 alone; a notch is `LPG` and `HPG` together. With the `FSRC` node at full scale, `FAMT` 127 moves the cutoff over nearly its whole range, up for a positive `FAMT` and down for a negative one. Against the same filter in floating point the output is within 1 LSB (`check_filter_fixed.py`).

**Channel to channel.** After the filter, with `x` the channel's result:

```
if SEND:  input[SEND] += (x × SAMT) >> 7
if NEXT:  input[NEXT] += x                      and the channel is not mixed
else:     AMP ? (AL += x × VOLL;  AR += x × VOLR) : (L += x × VOLL;  R += x × VOLR)
```

`NEXT` to a later channel puts two filters in a row: four poles, or a low-pass and a high-pass with their own cutoffs. `SEND` to an earlier channel, or to itself, closes a loop round the filters: up to a point it adds a second resonance to the sound; past it the loop sings by itself at a pitch its filters favour, held by the filters' 16-bit saturation, or more gently by a distortion in the loop (S5). A channel's own input is taken and cleared when it is worked, so what arrives later waits for the next sample.

### 4.8 The output: the amp, the clean path, the master volume

`AL`, `AR` are the sums of the `AMP` channels and `L`, `R` of the others. For each side:

```
back = delay[FBDLY samples ago]                            0 with FBAMT 0
fb   = FBSRC ? (FBAMT × node[FBSRC]) >> 15 : FBAMT         of 32 768
if BQ1 and BQ1FB:   back = biquad1(back)
p    = back × fb + e1;   e = p & 0x7FFF                    e1: e of the sample before; 0 with FBAMT 0
a    = distort((AL >> 9) + (p >> 15))                      MDIST; 4.6
if BQ0:             a = biquad0(a)
if BQ1, not BQ1FB:  a = biquad1(a)
delay[now] = clamp(a, −131072, 131071)                     18 bits
x    = (L >> 9) + ((a × AMPVOL) >> 5)
Y    = Y1 + ((x − x1) << 10) − (Y1 >> 10)                  the DC blocker, 7.6 Hz; x1, Y1: the sample before
out  = sat16(((Y >> 10) × MVOL) >> 5)
```

A biquad, with its two last inputs and outputs kept with 8 fraction bits:

```
xf  = x << 8
acc = b0 × xf + b1 × x1 + b2 × x2 − a1 × y1 − a2 × y2
y   = sat32((acc + 2^21) >> 22);   result = (y + 128) >> 8
x2 = x1;  x1 = xf;  y2 = y1;  y1 = y
```

- **The amp** is for sounds that must be distorted together: the strings of a guitar chord are, and that is what makes a power chord. A channel's own distortion distorts what is in that channel.
- **The biquads** are whatever software's five numbers make them: a low-pass for a speaker cabinet, a shelf for bass or treble, a peak. They are for a tone that is set and left; a sweep is a channel filter's work. To use them on everything, send every channel to the amp with `DRIVE` 0.
- **The amp's loop.** The amp's output comes back into its input `FBDLY` samples later, `FBAMT`/32 768 of it. A long delay is an echo, and biquad 1 in the loop (`BQ1FB`) makes each repeat duller. A delay of one cycle of a note makes the loop ring at that note: a click of noise into it is a plucked string (Karplus-Strong), and a low-pass in the loop is the string's damping. With the distortion on, a `FBAMT` that would grow without end is held by the clipping: a chord takes off into a howl at the pitch the loop and its biquad favour, as a guitar does facing its amp. The amount is 16 bits because its uses are at the two ends. An echo is in the middle: 15 000 is a repeat at half the level. A string is near the top: at 220 Hz 32 512 dies in two seconds, 32 700 in four and 32 760 rings on past six. A howl at a high drive is near the bottom: with the demo tune's amp (`DRIVE` 14) it starts under a held chord at 200 to 500 and comes up as the chord dies away, sooner the higher the feedback and the better `FBDLY` fits the note; above about 1500 it is a square wave alone at once, the chord gone. A node named in `FBSRC` scales the feedback by its value: an envelope swells and releases the howl with the note, and no software has to ramp `FBAMT`; from a slow sine generator the howl pulses, for a negative value turns the feedback over and the loop then favours other pitches or none. The distortion's own 29 samples (with `OS` 2 and a `DRIVE`) and a sample or two of the biquads are part of the loop's length. Without the distortion a loop gain of 1 or more grows until the delay's 18 bits clip it.
- **The DC blocker** keeps its output `Y` with 10 fraction bits. Without them it is wrong either way: truncated, it leaves an offset of about −500; rounded, it sticks wherever it is within 512 of 0, and a string that has died away leaves the output off centre.
- **The feedback product's dropped bits are kept** (`e`) and added to the next sample's product. Dropped, each time round the loop loses up to 1 from every sample, and a quiet string dies at that rate whatever `FBAMT` is: in a second or so. Rounded instead, a loop near 1 never falls silent. Kept, nothing is lost on average and the loop dies at its own rate. One 15-bit register a side.

### 4.9 Time

Estimates, to be measured in the core (S14). An envelope is about 3 clocks: 32 of them, 100. A generator is about 14, with three inputs and the pitch and level multiplies: 32, 450. A channel's distortion at `OS` 2 is about 40 clocks (two filters of 15 multiplies and the shape twice) and its filter about 45 (nine wide multiplies and a division): eight channels, 700. The amp is two distortions and four biquads of five multiplies: about 120. With the mix, about 1,400 clocks an output sample; at 100 MHz and 48 kHz there are 2,083. As in `audio_engine`, a late engine delays the sample; `rate` is the machine's choice.

### 4.10 Reset and the settings

`rst` clears the envelopes to 0 in release, every `P`, `y`, each envelope's last key to up, the noise registers to their seeds, the filters' and biquads' state, the distortions' filters, the channels' waiting inputs, the output and `rb_q`. The delay RAM is not cleared: `FBAMT` should be 0 across a reset until `FBDLY` samples have passed. The settings and wavetables are kept in RAM and are not reset: after configuration they are all 0, so nothing sounds (`LEVEL` 0, `MVOL` 0). Software writes an instrument's settings before it opens its gates, and `MVOL` and `AMPVOL` before anything (S13).

### 4.11 The delay and the wavetables in the machine's memory

The core's own RAM for these is 18 of its 22 or so block RAMs: 16 for the delay at `DLEN` 14 and 2 for 16 wavetables (S14). A machine with an SRAM and little block RAM moves them out.

**`DLMEM`: the delay.** Each output sample the amp reads two words (left and right, `FBDLY` samples back) and writes two (this sample's). The word for sample position p of side s (0 left, 1 right) is at `DLBASE` + 2 × (p mod 2^`DLEN`) + s. The reads are asked when the output sample starts, so that they are back by the time the amp is worked, and the writes follow the amp. Two things differ from the delay in the core:

- A sample is kept in 16 bits, not 18: `delay[now] = sat16(a)`. The amp's output passes 16 bits only when a distortion's overshoot does (4.6), by a tenth at most. In the model the demo tune's howl and a plucked string come out the same, sample for sample, with either; an amp driven harder could differ (S24).
- `DLEN` goes to 16 and `FBDLY` is then 16 bits: 65,535 samples, 1.37 s at 48 kHz, in 131,072 words. Software can also clear the delay itself, by writing its memory, in place of waiting for it to empty (5).

With `FBAMT` 0 the amp makes no reads; it still writes, so that the delay holds the sound when the feedback is turned up.

**`WTMEM`: the wavetables.** A generator with `WAVE` 5 reads its two samples `a` and `b` (4.3) from the words at `WTBASE` + 256 × `TABLE` + `ph[15:8]` and the one after (the table's first after its last). A sample is a 16-bit signed number. Software fills the tables by writing the machine's memory, at any time. A generator at `LEVEL` 0 makes no reads.

**Time.** A read is back about 20 clocks after it is asked, as `audio_engine` allows for; it depends on what else the scheduler serves. The delay is four accesses an output sample. A wavetable generator is two reads, 40 clocks if the engine waits for each: eight of them fit beside the rest (4.9) and thirty-two do not. An engine that asks for a generator's reads ahead and works other generators meanwhile would fit more; that is not in this draft (S24).

## 5. How a machine uses it

- A wrapper with the machine's registers: each write becomes a `set_we` with its byte enables; a read gives `rb_q` a clock after `rb_re`. Wavetable writes become `wt_we`.
- `gate` from a register bit a note, or from a MIDI or tracker engine.
- **Instruments are software's.** A driver keeps, for each instrument, how many generators and envelopes a note of it takes and their settings, and hands out free generators, envelopes and notes as keys go down. The simplest driver gives every note four generators, four envelopes and a channel, which is the fixed voice of other chips; `Fm2OnBanks` in the model does exactly that.
- Notes: software writes `FREQ`. A table of 24-bit frequencies for the 128 MIDI notes at the machine's sample rate fits 384 bytes.
- Movement of pitch: vibrato is a slow generator into the pitch of the note's generators (4.5). A bend, a slide or a drum's falling pitch are still software's `FREQ` writes from a timer interrupt (the model's demos write every 5 ms).
- Wavetables: software works out a cycle from the harmonics it wants, `sample[i] = Σ amp[n] × sin(2π n i / 256)`, scales it to 16 bits and writes its 256 samples. A table with H harmonics played at f Hz has partials up to H × f: where that passes half the sample rate the top ones alias, so a sound for the whole keyboard is a few tables, with fewer harmonics for the higher notes.
- Biquads: software works out the five numbers from the shape it wants with the usual formulas (the "Audio EQ Cookbook"'s; `test/fm_synth/model/biquad.py` has low-pass, high-pass, peak and the two shelves), divides by `a0` and writes them in 2.22. Unstable numbers make an unstable filter: the core does not check.
- A plucked string: `FBDLY` = sample rate / the note's frequency, less the loop's other delays; software writes it for each note.
- The amp's loop from one use to another (a howl, then a string): the delay still holds the old sound and would bring it round at the new `FBAMT`. Set `FBAMT` to 0 and silence the amp's channels for 2^`DLEN` samples (a third of a second) first.
- With `DLMEM` or `WTMEM`: the core's memory port is one more requester on `dmac.v`, below video. Software sets `DLBASE` and `WTBASE` to memory it keeps for them, clears the delay's memory before `FBAMT` is first raised, and writes the tables there.
- `rate` from a register or a constant: `clk` / 48 000 for 48 kHz. The envelope and filter tables are for 48 kHz.
- `out_l` and `out_r` to `sigma_delta2` modulators, to the `hdmi_packets` audio input, or added to `audio_engine`'s output.

## 6. Test plan

| Test | What it checks |
|------|----------------|
| `test/fm_synth`, random | (As it stands: `model/gen_vectors.py` writes random settings, wiring, wavetables and gates and the model's output for them, and `tb_fm_synth.v` plays them to the core: four seeds of 4,000 samples, every sample compared. Seven faults put into the core on purpose were each caught. To come with the later stages: the rest of this row.) The core against a bit-exact model of section 4: random settings and random wiring (generators bending earlier, later and themselves, rings, shared envelopes, channels into later, earlier and themselves), every wave, sync and ring, random wavetables and biquads, the amp's loop at random lengths, gates at every point of the engine's work, writes and reads during a sample, rates down to 1, each bank at its full and at a smaller count, each parameter off. Every output sample compared |
| `test/fm_synth`, targeted | A sine generator against a floating-point sine; each shape against its formula at every drive; the half-band filter's response; a step into a channel's filter against the floating-point filter; a biquad's gain at four frequencies against its formula; an amp loop of a known length ringing at its pitch; a pick of a part that is not built; a reset |
| Listening model | `test/fm_synth/model/fm3_model.py` and its demos write WAV files: the sounds this draft was chosen by |
| `drivers.sh`, the machines | As for the other cores |

## 7. Open points

| # | Point |
|---|-------|
| S1 | The design, Jon's decisions by ear (13 December 2026): tone generators with six waves and wavetables; a filter that a generator moves; distortion before the filter; biquads at the end, set by software; audio feedback through a filter; then banks of notes, envelopes, generators and channels in place of a fixed voice, so an instrument takes the generators it needs; rings of generators and a channel's send both kept; then (14 December) every output a node that any input can name. Two earlier designs were dropped: the first (two shared filters with routing, bit-crushers, a drive that followed the envelope, a gain of 256) as too complicated, the second (a fixed voice of four generators and a filter) for the banks, which hold it as one wiring: seven of its sounds, 1.65 million samples, come out the same from both models |
| S2 | Envelope times (4.4) are formulas chosen for the model and heard only in its demos; the 16 rates and the straight-line attack to be confirmed |
| S3 | Bending depth: ±2 cycles for a full-scale generator, a feedback of 8 − `FB`; to be confirmed by ear |
| S4 | The filter in the core: its multiplies are 32 bits by 25, wider than one DSP block; the division for `a1` is needed every sample only with an `FSRC` (else when `FCUT` or `RES` changes) |
| S5 | The channel send's loop, measured in the model (`loops_demo.py`: a low-pass channel sending to a band-pass channel that returns into it): with `SAMT` to 45 the notes stand clear of the loop; at 60 the loop sings alone at the filter's saturation and drowns them. With a soft clip in the loop the change is gradual. Where the edge is depends on the filters; there is no limit in the core |
| S6 | Movement of pitch: a generator's input with `WHAT` 1 gives vibrato and random pitch. A slide or a drum's falling pitch could be an envelope into the pitch; not yet tried |
| S7 | Four distortion shapes; the demos use soft, hard and asymmetric. Fold could go |
| S8 | Oversampling, measured in the first model (`check_alias.py`): a full-level 2.35 kHz sine through the soft clip at a gain of 8, aliased energy below 20 kHz against the whole: −28 dB at the sample rate, −63 dB at twice, −64 dB at four times, so `OS` is 1 or 2. Saturating the result at 48 kHz gave −38 dB: hence 4.6's rule. At the highest drives 2× gains about 8 dB and 4× no more; why is not understood |
| S9 | A distortion with a `DRIVE` delays 29 samples and one without does not: a channel with distortion is 0.6 ms behind one without. Heard only if the same sound is in both |
| S10 | The half-band filter in fixed point: the model's coefficients are floating point (a Kaiser window, 59 taps, β 6.8). The last floating point in the model |
| S11 | Wavetables: 256 samples a table (harmonics to about 100, 64 kbit for 16 tables) against 1,024; the interpolation's second read and multiply |
| S12 | Biquads: direct form 1, 2.22 coefficients, 8 fraction bits; within 0.1 dB of the formula for the shapes tried, down to a 60 Hz high-pass. The multiplies are 24 bits by 32 |
| S13 | `MVOL` and `AMPVOL` are 0 after configuration, so the core is silent until software writes them; the model starts them at 32. Either software writes them, or they become registers with a reset value |
| S14 | Size and timing in Vivado, after the first build. The delay is 2 × 16,384 × 18 bits (590 kbit of block RAM) at `DLEN` 14; a machine short of block RAM takes a smaller `DLEN` and has no long echo. Whether 64 generators fit the time is to be measured: each is about 8 clocks |
| S15 | The amp's loop is one for all `AMP` channels: one plucked string at a time, or an echo on everything sent to the amp |
| S16 | A generator is heard in one channel. To be heard in two (a dry and a filtered path, left and right) takes a second generator or a channel's send |
| S17 | Sync and ring take generator i − 1, whatever instrument it belongs to: software places a synced pair next to each other |
| S18 | A driver for software (5): the free lists and the instrument format are not this core's, but the banks are little use without one. A reference driver in the model, and its cost on a 68000 and a Z80, would show whether the wiring is too much to write a note |
| S19 | The models: `fm3_model.py` is this spec. `fm2_model.py` (the fixed voice) and `fm_synth_model.py` (the first design) are kept for their demos, which have not all been moved over |
| S20 | A howl: the feedback taken from before the distortion was tried and dropped: nothing then holds the loop, and below a gain of 1 it barely rings. The howl's amounts in 4.8 are for one amp setting and move with `DRIVE` and the biquad's peak: guidance for software to be worked out |
| S21 | A string's last trace: with a low-pass in the loop a few units of DC go round for many seconds after the string is inaudible (14 s after a pluck at 32 700: 7 of 32 768 at the output). Harmless to the ear; whether it matters to anything that follows is to be seen. Through `FBSRC` the amount stops just short: an envelope's value at 32 767 of 32 768, a generator's `y` at 32 638 |
| S22 | The nodes (14 December 2026), heard so far only in `graph_demo.py`. The older demos come out the same, sample for sample, with the old picks as nodes at `AMT` 32, before the noise seeds were changed. Open: a generator bent by its own channel's filtered output turns to noise at a high `AMT` with the filter open, and where that begins is not worked out; an envelope's key from a node is a level (above 0), so a sine holds it down for half its cycle and a pulse for its width; `AMT` is 7 bits and coarse for vibrato, which takes the source generator's `LEVEL` as well. A generator has three inputs so that one bent by another can have vibrato and tremolo as well |
| S23 | Sync and ring (S17) still take generator i − 1 and not a node |
| S24 | `DLMEM` and `WTMEM` (14 December 2026) are written here and not built or heard, but for the delay's 16 bits, which the model has (`dlmem`). Open: whether 16 bits a delay sample is always enough (the two sounds tried never pass it); reads asked ahead so that more than about eight wavetable generators fit; longer tables and more than 16 with `WTMEM`, which the memory would allow and `TABLE`'s 4 bits and `ph`'s 8 do not; what the scheduler's other requesters leave for four more accesses a sample; the byte order of a table's samples on the little-endian machine |
| S25 | Size, estimated before any RTL (14 December 2026): 2,500 to 3,500 LUTs, 6 to 8 DSP blocks, about 22 block RAMs of 36 kbit (delay 16, wavetables 2, the filter's `gtab` 2, the rest small), against `audio_engine`'s measured 650 LUTs and one DSP block. The xc7a35t has 20,800 LUTs and 50 block RAMs, the xc7a15t 10,400 and 25. The filter (32-bit by 25-bit multiplies, a division) is the least sure, for size and for 100 MHz |
| S26 | The core's first stage (14 December 2026): envelopes, generators, nodes, channels as mixers, the output. 16,000 random samples match the model. Vivado 2026.1, out of context, xc7a35t-2 at 100 MHz, placed and routed: 2,451 LUTs (346 as RAM), 1,474 flip-flops, 3 DSP blocks, 2 block RAMs of 36 kbit and 3 of 18 (wavetables, sine, read-back copy), +0.74 ns. An output sample takes 936 clocks: an envelope 4, a generator 19 to 27, a channel 6. Both are over S25's guess for these parts (about 1,200 LUTs and 550 clocks), so the whole core is likely nearer 5,000 LUTs, and with the channels' 700 clocks and the amp's 120 to come an output sample would be about 1,750 clocks of the 2,083 there are: it fits with little to spare. If more room is wanted the generators' steps can overlap, or be skipped where an input is not used. One multiplier was meant; the tools made three |
| S27 | The first stage again, for the machine it is for (14 December 2026). retro-spectrum's KS3 (xc7a35t-2) has about 10,900 LUTs, 32 block RAMs and 55 DSP blocks free, and clocks of 28.375 and 56.75 MHz, none of 100; its KS2 (xc7a15t) has about 600 LUTs free, and does not get this core. The engine is now cut for 56.75 MHz, 1,182 clocks an output sample at 48 kHz: a step holds a multiply and an add, each multiply has its own DSP block, a part's settings are taken in the last step of the part before, and the wavetable RAM is read at two places at once. An envelope is 2 clocks, a generator 5 (6 for a wavetable, and one more for each level input), a channel 2, the output 2: 387 clocks the longest sample in the test, where S26's was 936. 16,000 random samples match the model. Vivado 2026.1, out of context, at 17.621 ns, placed and routed: 2,782 LUTs (428 as RAM), 1,130 flip-flops, 22 DSP48E1, 4 RAMB36 and 3 RAMB18, worst setup slack 2.95 ns. The estimates of time in 4.9 and the 100 MHz of S14 and S26 are from before this. Open: the SRAM there has no free turn, so `DLMEM` and `WTMEM` have no use on that machine as it is; the slack inside the whole machine's build; the deliberate faults of S26 not yet tried again on this engine |
| S28 | The core as built (14 December 2026), for retro-z80 and retro68k, not retro-spectrum (S27 was a mistake of target): their KS3s (xc7a35t-2) at 100 MHz, a sample every 2,083 clocks, 2,500 LUTs at most and 1,500 hoped for, 16 to 20 block RAMs. It is one multiplier and one adder, worked a step a clock from a ROM of steps (`fm_synth_ucode.hex`, written by `test/fm_synth/model/ucode.py`, which says what a step is); what is kept between samples is in one RAM. **The list (since replaced: S29).** Each sample the engine works the units named by the settings from 0x300, a word a unit, in their order: bits 7 to 5 the kind (1 an envelope, 2 a generator, 3 a channel, 4 the amp; anything else ends the list, and the output is made), bits 4 to 0 which. Configured, the list is every envelope, generator and channel, then the amp: the design of this spec. A node worked earlier in the list gives this sample's value, one worked later the sample before's; a generator's sync and ring are from the generator numbered one below. Software pays in clocks for what it lists: about 8 for an envelope that is held or silent (25 to 35 moving), 28 for a generator with no inputs (60 to 90 with), 17 for a channel (65 more with distortion, 105 more with its filter), 60 for the amp (65 more a side with distortion, 35 a biquad a side), 30 for the output; the standard list with everything silent is 1,384. Measured, Vivado 2026.1, out of context, 100 MHz: 1,874 LUTs, 897 flip-flops, 2 DSP48E1, slack 0.36 ns; block RAM 29 RAMB36 and 11 RAMB18 with `DLEN` 14, of which the delay is 16. The test: random settings, wiring, lists and gates, 4 seeds of 1,200 samples, every sample as the model's; 15 deliberate faults caught. Changed in the model for it, all far above any level in use or within a step of 65,536: the distortion's two filters in whole numbers; the filter's g at most 2^24 - 1; the amp's input and the final mix held to 22 bits. Open: these sections rewritten for the engine and the list, with a table of costs; the delay too large for either machine's block RAM (shorter, or `DLMEM`); the rings doubled and the step ROM wide (about 4 block RAMs to win back); more packing of the filter and of a generator with inputs; a channel left out of the list keeps what is put in it, and the amp's node its last value; the timing's margin is thin |
| S29 | On and off, in place of S28's list (15 December 2026; Jon asked why a list was needed at all). The list only ever named the parts to work, so each part has a bit instead (2.5). The engine works the parts that are on, in 4.1's order; one that is off takes no clocks and keeps its state and its node's value. What the list could do and this cannot: another order, and a part twice in a sample; nothing used either. What this does and the list could not: a part is switched by one word, so the engine never sees a change half made, where a list kept short had to be moved up and down while the engine was reading it. The channels' and the amp's bits are taken as a sample starts, and the envelopes' and the generators' when the engine comes to each kind, so parts switched during a sample change over kind by kind. **What is sent to a channel or to the amp that is off is lost**: a generator's output, a channel's `NEXT` (which then goes nowhere) and `SEND`, an `AMP` channel's mix. At first it waited there, and came out at once when the part was switched on; the random test found that the model let it grow without limit where the core keeps 24 bits, and nothing is gained by keeping it. Software's rules: a part that sounds needs its envelope, its channel and (for an `AMP` channel) the amp on; an envelope switched off with its key down does not see the next key go down, and a generator switched off at a level leaves that value in its node, so a part is silenced, left on for a sample or more, and then switched off. Clocks, measured: 72 with every part off, 1,406 with every part on and silent; an envelope 8 at rest and 22 moving, a generator 27 (18 more for a wavetable, 28 more with one input, 46 with three), a channel 18 (72 more with its filter, 66 with its distortion, 128 with both), the amp 70 (132 more with its distortion, 74 a biquad). The demo tune, with the model's driver keeping on only the parts in use: about 1,600 clocks for most of its length, 2,081 at bar 9, and 2,426 for a fifth of a second as bar 5 starts, of the 2,083 there are; with every part on, about 2,650. Vivado 2026.1, out of context, xc7a35t-2 at 100 MHz with `DLMEM` 1 and `DLEN` 16: 2,070 LUTs (139 more than with the list), 1,012 flip-flops, 2 DSP48E1, 7 RAMB36 and 11 RAMB18, slack 1.54 ns. The test's random vectors switch random parts on and off every 100 samples. Open: the tune's one moment over; the model's driver (`driver.py`, `switch=True`) is the reference for S18; the same rules for a machine's driver in Z80 and 68000 code |
| S30 | Faster (15 December 2026), for the demo tune, which did not fit S29's engine: measured with its envelopes in their decays, as most are, its dearest moment was about 2,860 clocks of the 2,083 (S29's 2,426 was measured in their attacks, and is too low). Three changes to the steps, none to what is made: no idle step between two units of a kind (the assembler carries what one leaves under way into the next); a moving envelope's three writes are made in one run from its old level, and a decay's share as E F - T F with no wait for E - T; a generator with inputs passes by an input that is not used, moves its phase on at once with no pitch input, and with no level input sends its wave to its node and channel as a plain one does. Clocks, measured: every part on and silent 1,334; an envelope 7 at rest, 17 in its attack, 21 in its decay, 22 in its release; a generator 26, 8 more for a wavetable, 8 more bent by one input, 48 more with a pitch, a level and a times input; a channel 17; the rest as S29. The tune: 2,058 at its dearest moment (as bar 5 starts, 19 envelopes in decay and 7 in release), 1,795 at bar 9. Six runs of 1,200 random samples as the model, lint clean. Vivado as S29's: 2,027 LUTs, 1,012 flip-flops, 2 DSP48E1, 7 RAMB36 and 11 RAMB18, slack 1.69 ns. The step ROM holds 509 of its 512. Open: the tune's margin is 1%, and a machine's memory waits (`DLMEM`) come on top where the amp is on; a step between units could still go (the envelope's last write takes its state three clocks late, so not without care); the deliberate faults not yet tried on this engine |
| S31 | The envelopes in a unit of their own (15 December 2026; Jon asked why nothing was done in parallel). They are no longer worked by the steps: as a sample starts, a small unit with its own multiplier works those that are on, the lowest number first, five clocks each (one for each that is off on the way), and the steps wait for it before the first generator. It keeps a second copy of the envelopes' settings and of their on bits, and each envelope's level, state and key in a RAM of 32 words; where a step asks the state RAM for an envelope's node or for its top 16 bits, it is given them from there. The arithmetic is 4.4's, and the model is unchanged. Clocks, measured: every part off 70, every part on and silent 1,262; an envelope 5, whatever it is doing (the first few are worked while the steps read the delay's settings, and cost nothing); a generator 26, a channel 16, the amp 68; the rest as S30. The tune: 1,652 at its dearest moment and 1,430 at bar 9, of 2,083. Six runs of 1,200 random samples as the model, lint clean. Vivado as S29's: 2,407 LUTs (380 more than S30), 1,110 flip-flops, 3 DSP48E1, 7 RAMB36 and 10 RAMB18, slack 1.08 ns. The step ROM holds 453 of its 512. Open: 2,407 is 93 under the machines' ceiling of 2,500; S29's 32-bit scan of the on bits and the settings' second copy are where LUTs could be won back; the deliberate faults |
| S32 | Fewer LUTs (15 December 2026; Jon asked for a step back). Measured by building the core with one thing left out at a time (synthesis alone, of 2,128): the envelopes' unit 313, the shift after the adder 172, the distortion's shapes 170 with a DSP block and a block RAM, the filter's division 156, the delay in the machine's memory 66, the limit 49. Changed, none of it in what is made: the limit is one masked test in place of ten comparisons (about 300 LUTs: it had been the largest thing); the envelopes' unit keeps nothing of its own, for the steps wait while it works, so it reads the settings and the constants ROM (its rates' numbers) and reads and writes the state RAM through their ports, an envelope's level, state and key in one word at 32 + e of region 1 and its node at 33 + e of region 0; three flags and a condition only the envelope's steps had used are gone. An envelope is now 7 clocks, and one that is off 1: every part off 106, every part on and silent 1,334; the tune 1,718 at its dearest moment and 1,494 at bar 9. Six runs of 1,200 random samples as the model, lint clean. Vivado as S29's: 1,942 LUTs, 1,083 flip-flops, 3 DSP48E1, 7 RAMB36 and 10 RAMB18, slack 0.82 ns (S31's unit, with its own RAM: 2,407 and 1.08). The worst path is in the envelopes' unit, which makes an envelope's new level and writes it in one clock: a clock more there gives 1.4 ns for 32 clocks a sample, and is not taken unless a machine's build needs it (Jon). Tried and dropped: one adder for all three of the unit's sums (119 fewer LUTs, but timing failed by 0.2 ns on a path the tools cannot know is never used). Open, each a trade: the division a bit a clock (about 70 LUTs for 13 clocks a filter with no distortion); a plainer walk through the on bits (about 40 for a clock a part that is off); the shapes worked by the steps |
