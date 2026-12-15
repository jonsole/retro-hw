# Programming the FM synthesiser

`fm_synth` is a sound chip built from small parts that software joins together. This guide is for whoever writes that software.

- Sections 1 to 4 explain how it works, one idea at a time.
- Section 5 builds a complete example, step by step.
- Sections 6 to 9 are reference: a driver, every setting, wiring, and things that catch people out.

The exact arithmetic is in the spec, `docs/spec/fm_synth.md`. The core is still a draft: what is written here is as built on 15 December 2026 and can change. The example in section 5 has been played on the model and on the core (`test/fm_synth/model/guide_example.py`).

## 1. The picture

Think of a rack of small boxes. Each box does one simple job. Nothing is joined to anything until software says so, and a sound is made by joining a few boxes together.

| Part | How many | What it does | Think of it as |
|------|----------|--------------|----------------|
| Note | 16 | Holds a pitch, and has a key that is up or down | One key of a keyboard, which you can tune to any pitch |
| Envelope | 32 | Shapes loudness over time, starting when a key goes down | How a sound swells and dies away: a pluck, an organ, a slow pad |
| Generator | 32 | Makes a wave at a note's pitch, as loud as an envelope says | An oscillator: the thing that makes the tone |
| Channel | 8 | Collects generators; can distort and filter them; has a left and a right volume | One strip of a mixing desk, with effects |
| The amp | 1 | A distortion, two tone filters and an echo, shared by the channels that ask for it | A guitar amplifier with an echo pedal |
| The output | 1 | Adds everything up; has the master volume | The desk's master fader |

Parts are numbered from 0: note 0 to note 15, generator 0 to generator 31.

The simplest sound uses one of each:

```
 key 0 ──► NOTE 0 ────── pitch ──────► GENERATOR 0 ──► CHANNEL 0 ──► OUTPUT
              │                             ▲
              └── key ──► ENVELOPE 0 ── loudness
```

**Joining is done with numbers.** There are no leads. Each part's settings name the parts it uses: "generator 0, take your pitch from note 0 and your loudness from envelope 0, and be heard in channel 0". A richer instrument simply uses more parts: a hi-hat is one generator, a piano six. Parts can be shared: three generators can follow one envelope.

**Software does only two things:**

- It writes settings. A setting is a 16-bit word at one of 1,024 addresses. In this guide `fm_write(address, value)` writes one.
- It presses and releases the 16 keys, one for each note. In this guide `fm_keys(bits)` sets them: bit 0 is note 0's key.

Your machine decides how those two reach the core (which registers); the addresses in this guide are the core's own.

## 2. How the sound flows

Follow it from the keys at the top to the output at the bottom:

```
 keys ───► NOTES ──────────────────── pitch ─────────────────┐
             │ key                                           ▼
             ▼                                        ┌─────────────┐
        ENVELOPES ───────────── loudness ───────────► │ GENERATORS  │
                                                      │ make waves  │
                                                      └──────┬──────┘
                                              each is heard in one channel (or in none)
                                                             ▼
                               ┌───────────────────────────────────────────────┐
                               │ CHANNEL:  add up ─► distort ─► filter ─► volume│
                               └────────────┬─────────────────────┬────────────┘
                                            │ normally            │ if the channel asks for the amp
                                            │                     ▼
                                            │          ┌───────────────────────────────┐
                                            │          │ THE AMP                       │
                                            │          │ add up ─► distort ─► filters ─┼──┐
                                            │          │    ▲                          │  │
                                            │          │    └──── echo (a delay) ◄─────┼──┤
                                            │          └───────────────────────────────┘  │
                                            ▼                                             │
                                        clean mix ───────────────► + ◄────────────────────┘
                                                                   ▼
                                                        master volume ─► left, right
```

In words:

1. A key goes down. Every envelope that listens to that note starts to rise.
2. Each generator makes its wave at its note's pitch. Its envelope sets how loud it is at each moment.
3. Each generator is heard in one channel. The channel adds up its generators, then can distort them, then can filter them (a filter removes part of the sound: a low-pass removes the bright top). Then its two volumes place it between left and right.
4. A channel normally goes straight to the clean mix. If it asks for the amp, it goes there instead, with the other channels that asked: they are distorted and filtered together, and the amp's echo can bring the sound back round.
5. The clean mix and the amp are added, and the master volume sets the final level.

Two facts to remember:

- **Nothing sounds until the master volume is written.** Every setting is 0 when the FPGA starts, including the master volume. A reset does not change the settings.
- **How loud things are.** One generator at full level in a channel at full volume uses an eighth of the output's range (with the master volume at its normal 32). Eight of those together just reach full scale.

## 3. Parts that move other parts

So far a generator is only something you hear. Its second use is the heart of this chip: **the output of one part can move another part.** A slow generator can wobble another's pitch (vibrato). A fast one can bend another's wave so that its tone changes (this is FM, the sound of the Yamaha chips). An envelope can open and close a filter.

To make that possible, every part that produces a value has a **node number**, and wherever a setting asks "moved by what?" you give a node number:

| Node number | Which part | Its value |
|-------------|------------|-----------|
| 0 | Nothing | 0 |
| 1 to 32 | Generator 0 to 31 (so generator i is node i + 1) | Its wave, −32,768 to 32,767 |
| 33 to 64 | Envelope 0 to 31 (envelope e is node e + 33) | Its level, 0 to 32,767 |
| 65 to 72 | Channel 0 to 7 (channel c is node c + 65) | Its sound after its filter |
| 73 | The amp | Its output |

A node can be plugged in at four places:

| Where | What the node does there |
|-------|--------------------------|
| A generator's three **inputs** | Each input names a node and one of four effects, below |
| A channel's **filter** | Moves the filter's cutoff up and down: a sweep or a wobble |
| An envelope's **key** | The envelope starts whenever the node goes above 0, instead of when a key is pressed: a rhythm that plays itself |
| The amp's **echo amount** | Swells the echo up and down |

The four effects of a generator's input:

| Effect | What you hear | Typical use |
|--------|---------------|-------------|
| Bend | The tone changes: brighter and harsher the harder it is bent | FM: bells, electric pianos, brass, basses |
| Pitch | The pitch moves up and down | Vibrato, sirens |
| Level | The loudness moves up and down around its own level | Tremolo |
| Times | The sound is multiplied by the node | A second envelope; metallic "ring modulator" sounds |

A generator that only moves other parts is usually not heard in any channel itself.

## 4. Switching parts on and off

### Why: the core has a fixed amount of time

The core makes sound one sample at a time, 48,000 samples every second. For each sample it goes round the parts in turn and does each one's sums: it moves an envelope one step along, makes a generator's next value, runs a channel's filter once. Then it adds up what the channels and the amp made, and that is the sample.

The core is small because it does one sum at a time. Between one sample and the next it has **2,083 ticks** of its clock, and every part it visits uses some of them **whether or not that part is making any sound**. A generator that is silent still costs its 26 ticks.

If a sample's work needs more than 2,083 ticks, every sample comes late, and the music slows down and drops in pitch. So software has a fixed budget of time to spend.

### How: a bit for each part

Every part has a bit that switches it on or off. The core visits only the parts that are on.

**A part that is off is frozen.** It takes no time, makes no sound and does not change. Its settings are kept. Switch it on again and it carries on from where it stopped.

The bits are five ordinary settings. A 1 is on.

| Address | Bits | Switches |
|---------|------|----------|
| `0x300` | 15–0 | Envelopes 0 to 15 |
| `0x301` | 15–0 | Envelopes 16 to 31 |
| `0x302` | 15–0 | Generators 0 to 15 |
| `0x303` | 15–0 | Generators 16 to 31 |
| `0x304` | 7–0 | Channels 0 to 7 |
| | 8 | The amp |

When the FPGA starts, every part is on. That always works and you never have to think about it, but it costs 1,262 ticks with everything silent: well over half the budget is gone before a note is played. It is fine for trying things out and for small tunes.

To use only envelopes 0 and 1, generators 0 to 2 and channel 0:

```c
fm_write(0x300, 0x0003);    /* envelopes 0 and 1    */
fm_write(0x301, 0x0000);
fm_write(0x302, 0x0007);    /* generators 0, 1, 2   */
fm_write(0x303, 0x0000);
fm_write(0x304, 0x0001);    /* channel 0; no amp    */
```

That costs about 175 ticks in place of 1,262.

A write replaces a whole word, so software keeps its own copy of the five words. To switch one part, it changes the bit in its copy and writes that word. One write switches a part, and the core takes it cleanly: there is no moment when a change is half made.

### Three rules

1. **Switch on everything a sounding part needs:** a generator's envelope, the channel it is heard in, and the amp if that channel goes to the amp. Sound sent to a channel or to the amp that is off is simply lost: nothing is saved up for when it is switched on.
2. **Let a part come to rest before you switch it off.** Set a generator's level to 0 first. Switch an envelope off only after it has seen its key go up; frozen with its key down, it will not notice the next key press.
3. **The order is fixed:** envelopes 0 to 31, then generators 0 to 31, then channels 0 to 7, then the amp. A part can only use what has already been visited in this sample. If it names a part that comes later (or itself), it gets that part's value from the sample before. That is rarely heard, but it is why a generator that bends another is best given the lower number.

### What each part costs

Measured on the core, in ticks of its clock:

| Part | Ticks |
|------|-------|
| Making the sample: always | 70 |
| An envelope, at rest or moving | 5 |
| A generator that nothing moves | 26 |
| ... if it plays a wavetable | 8 more |
| ... if another part bends it | 8 more |
| ... if three parts move its pitch and level | 48 more |
| A channel, plain | 16 |
| ... with its filter on | 72 more |
| ... with its distortion on | 66 more |
| ... with both | 128 more |
| The amp, plain | 68 |
| ... with its distortion on | 132 more |
| ... for each of its two filters in use | 74 more |

To see whether a tune fits, add up its busiest moment. For example: 16 envelopes (80), 20 generators (520) of which 8 are bent by another (64 more), 4 channels (64) all with filters (288) and one with distortion (66), and the amp with its distortion and one filter (274), plus the fixed 70, come to about 1,430. That fits easily.

The envelopes are cheap because they have a small unit of their own beside the main engine. (The first few cost nothing at all: they are worked while the engine is still getting ready.)

The 75-second demo tune is a useful yardstick. With every part on it does not fit. With its driver switching on only the parts in use it does, with a fifth of the time to spare: its busiest moment needs 1,652 ticks, and its next busiest passage about 1,430.

## 5. A worked example

Five steps, each adding to the one before: a note, vibrato, a bell, a bass with a filter sweep, an echo. `guide_example.py` plays exactly this; `test/fm_synth/build/guide_example.wav` is the result.

### Helpers

Every setting is a word with several small fields packed into it. These helpers do the packing, so that the steps below read in plain terms. Section 7 lists every field.

```c
/* Your machine provides these two. */
void fm_write(uint16_t address, uint16_t value);    /* write one setting                  */
void fm_keys(uint16_t bits);                        /* the 16 keys: bit n is note n's key */

enum { SINE, SAW, TRIANGLE, PULSE, NOISE, WAVETABLE, STEADY };      /* a generator's wave    */
enum { BEND, PITCH, LEVEL, TIMES };                                 /* an input's effect     */
#define GEN_NODE(i)   (1 + (i))                                     /* node numbers          */
#define ENV_NODE(e)   (33 + (e))
#define NOT_HEARD     (-1)
#define USE_FILTER    1                                             /* a channel's switches  */
#define TO_AMP        2
#define SOFT          0
#define DRIVE(shape, amount)  ((shape) << 2 | (amount) << 4)
#define MVOL    0x280                                               /* master volume         */
#define MCTRL   0x282                                               /* the amp's switches    */
#define AMPVOL  0x283                                               /* the amp's volume      */
#define FBAMT   0x284                                               /* echo: how much        */
#define FBDLY   0x285                                               /* echo: how long        */

/* A note's pitch, in Hz. */
void set_note(int n, double hz) {
    uint32_t f = (uint32_t)(hz * 349.5253 + 0.5);
    fm_write(0x000 + 2 * n, f & 0xFFFF);
    fm_write(0x001 + 2 * n, f >> 16);
}

/* An envelope: four numbers from 0 to 15, and the note whose key starts it.
   attack: how fast it rises. decay: how fast it then falls to the sustain level.
   sustain: the level it holds while the key is down (15 full, 0 silent).
   release: how fast it dies away when the key goes up. A higher number is faster. */
void set_envelope(int e, int attack, int decay, int sustain, int release, int note) {
    fm_write(0x040 + 2 * e, attack | decay << 4 | sustain << 8 | release << 12);
    fm_write(0x041 + 2 * e, note);
}

/* A generator: its wave; its pitch as a multiple of its note's; its level (0 to 255);
   the note its pitch comes from; its envelope; the channel it is heard in (or NOT_HEARD). */
void set_generator(int i, int wave, int multiple, int level, int note, int envelope, int channel) {
    fm_write(0x100 + 8 * i, wave | multiple << 3 | 1 << 9);
    fm_write(0x102 + 8 * i, level);
    fm_write(0x103 + 8 * i, note | envelope << 4 | (channel + 1) << 9);
}

/* One of a generator's three inputs (which: 0, 1 or 2): the node, its effect, how much (-64 to 63). */
void set_input(int i, int which, int node, int effect, int amount) {
    fm_write(0x104 + 8 * i + which, node | effect << 7 | (amount & 0x7F) << 9);
}

/* A channel: its switches, and its left and right volume (0 to 64). */
void set_channel(int c, int switches, int left, int right) {
    fm_write(0x200 + 8 * c, switches);
    fm_write(0x201 + 8 * c, left | right << 8);
}

/* A channel's filter as a low-pass: cutoff (0 to 2047), resonance (0 to 15),
   and the node that moves the cutoff with how far (-128 to 127). */
void set_filter(int c, int cutoff, int resonance, int node, int amount) {
    fm_write(0x202 + 8 * c, 0x000F);
    fm_write(0x203 + 8 * c, cutoff);
    fm_write(0x204 + 8 * c, resonance | (amount & 0xFF) << 8);
    fm_write(0x205 + 8 * c, node);
}

/* One of the amp's two filters (k: 0 or 1): its five numbers. */
void set_biquad(int k, int32_t b0, int32_t b1, int32_t b2, int32_t a1, int32_t a2) {
    int32_t v[5] = { b0, b1, b2, a1, a2 };
    for (int j = 0; j < 5; j++) {
        fm_write(0x290 + 10 * k + 2 * j, v[j] & 0xFFFF);
        fm_write(0x291 + 10 * k + 2 * j, (v[j] >> 16) & 0xFF);
    }
}
```

### Before anything: the volumes

```c
fm_write(MVOL, 32);                 /* master volume: 32 is normal */
fm_write(AMPVOL, 32);               /* the amp's volume, for step 5 */
```

### Step 1: one note

One generator makes a sine wave at note 0's pitch. Envelope 0 shapes it. It is heard in channel 0.

```c
set_note(0, 440.0);                          /* note 0 is the A above middle C               */
set_envelope(0, 13, 8, 10, 9, 0);            /* quick rise, settles at 10 of 15; key: note 0 */
set_generator(0, SINE, 1, 255, 0, 0, 0);     /* full level; note 0, envelope 0, channel 0    */
set_channel(0, 0, 64, 64);                   /* no effects; full volume left and right       */

fm_keys(1);                                  /* note 0's key down: the note starts           */
/* ... later ... */
fm_keys(0);                                  /* key up: it dies away                         */
```

### Step 2: vibrato

A second generator moves the first one's pitch gently up and down. It runs far too slowly to be heard as a tone (5.5 times a second), and it is not heard in any channel. It takes its speed from note 15, a note that no key ever plays. Its own envelope rises slowly, so the vibrato creeps in after the note has started, as a player would do it.

```c
set_note(15, 5.5);                               /* note 15: the vibrato's speed              */
set_envelope(5, 6, 0, 15, 8, 0);                 /* rises over 0.4 s; started by note 0's key */
set_generator(6, SINE, 1, 3, 15, 5, NOT_HEARD);  /* level 3: a gentle wobble                  */
set_input(0, 0, GEN_NODE(6), PITCH, 16);         /* generator 0's first input: moved by it    */
```

The wobbling generator's level (3) and the input's amount (16) together set the depth. Pitch is sensitive: these two small numbers give about a tenth of a semitone each way.

### Step 3: a bell

This is FM. Two sine generators play the same note. Generator 1 is not heard: it bends generator 2's wave, which turns a plain sine into a bright metallic tone. Generator 1 runs at 7 times the note's pitch and generator 2 at twice it; that odd pair is what makes it a bell and not a flute. Each has its own envelope, so the brightness dies away a little before the sound does.

```c
set_note(1, 523.25);
set_envelope(1, 15, 4, 0, 5, 1);                 /* for the bending: struck, then dying away  */
set_envelope(2, 15, 3, 0, 5, 1);                 /* for the sound: the same, a little slower  */
set_generator(1, SINE, 7, 90, 1, 1, NOT_HEARD);  /* the bender: level 90 is how hard it bends */
set_generator(2, SINE, 2, 150, 1, 2, 1);         /* the one you hear, in channel 1            */
set_input(2, 0, GEN_NODE(1), BEND, 32);          /* generator 2 is bent by generator 1        */
set_channel(1, 0, 64, 64);

fm_keys(2);                                      /* note 1's key                              */
```

The bender's level is the control that matters. At 0 you hear a pure sine; at 60 a mellow tone; at 150 a harsh one. Whole-number pitch multiples such as 1 and 2 give tuneful sounds (pianos, brass); pairs like 7 and 2 give bells and metal.

### Step 4: a bass with a filter sweep

Three generators in channel 2 make a thick raw tone: two sawtooth waves slightly out of tune with each other, and a pulse wave. The channel distorts them a little and passes them through its filter. Envelope 4 moves the filter: it flicks open at the start of each note and closes again, which is the "wow" of a synthesiser bass. The channel names the envelope's node directly, so no generator is used up for the sweep.

```c
set_note(2, 55.0);
set_envelope(3, 15, 4, 12, 9, 2);                /* the loudness                              */
set_envelope(4, 15, 7, 1, 8, 2);                 /* the sweep: up at once, down in 0.15 s     */
set_generator(3, SAW, 1, 90, 2, 3, 2);
set_generator(4, SAW, 1, 90, 2, 3, 2);
fm_write(0x122, 90 | 6 << 8);                    /* generator 4 again: level 90, detune 6     */
set_generator(5, PULSE, 1, 60, 2, 3, 2);
fm_write(0x129, 1024);                           /* generator 5's pulse: a quarter wide       */
set_channel(2, USE_FILTER | DRIVE(SOFT, 5), 60, 60);
set_filter(2, 450, 9, ENV_NODE(4), 100);         /* closed at 110 Hz; envelope 4 opens it     */

fm_keys(4);                                      /* note 2's key                              */
```

The two plain `fm_write` lines set fields that the helpers leave out. Detune and pulse width are in section 7.

### Step 5: an echo

The bell's channel is sent to the amp, and the amp's echo is switched on: its output comes back a quarter of a second later at a little under half the level, again and again. One of the amp's filters is placed in the echo's path as a low-pass, so each repeat is duller than the one before, as a real echo is.

```c
set_biquad(1, 0x011874, 0x0230E8, 0x011874, 0x99F842, 0x2A698F);   /* a low-pass at 2.2 kHz    */
fm_write(MCTRL, 6);                 /* use filter 1, and put it in the echo's path            */
fm_write(AMPVOL, 30);
fm_write(FBDLY, 12000);             /* how long: 12,000 samples is a quarter of a second      */
fm_write(FBAMT, 15872);             /* how much comes back: 32,768 would be all of it         */
set_channel(1, TO_AMP, 64, 64);     /* the bell's channel now goes to the amp                 */
```

The five numbers of an amp filter come from standard formulas (section 7). The echo needs a delay at least 12,000 samples long, which is a choice made when the core is built into the machine (section 8).

### Switching on only what the example uses

The example uses envelopes 0 to 5, generators 0 to 6, channels 0 to 2 and the amp. These five writes switch those on and everything else off:

```c
fm_write(0x300, 0x003F);            /* envelopes 0 to 5                  */
fm_write(0x301, 0x0000);
fm_write(0x302, 0x007F);            /* generators 0 to 6                 */
fm_write(0x303, 0x0000);
fm_write(0x304, 0x0107);            /* channels 0 to 2, and the amp      */
```

With all three notes sounding the example then takes 634 ticks a sample at most, measured on the core. Left on, the 56 parts it does not use would add about 860.

## 6. Writing a driver

A tune does not want to think about part numbers. A driver is the small piece of software that hands parts out. `test/fm_synth/model/driver.py` is a working one in Python; this is its method.

1. **An instrument is a table.** It says how many envelopes and generators one note needs, and their settings, with the part numbers left open.
2. **Keep three free lists:** notes, envelopes, generators.
3. **Key down:** take what the instrument needs from the free lists. Write the settings with the real part numbers filled in, switch the parts on, write the note's pitch, then press its key.
4. **Key up:** release the key. Wait for the sound to die away (the instrument says how long). Then set the generators' levels and inputs to 0 and point the envelopes at a note that is never played.
5. **One timer tick later,** switch those parts off and put them back on the free lists. The wait lets each part come to rest (rule 2 of section 4).
6. **Channels belong to the tune,** not to a note: "channel 2 is the bass, with this filter". The driver keeps a channel on while a generator that is on is heard in it and for a third of a second after, and the amp while a channel that is on goes to it or its echo is on.

Write a note's settings before its key goes down. A setting is used as soon as the core next reads it, so changing a note while it sounds can give one sample that is half old and half new.

Pitch that moves in a way a slow generator cannot do (a slide between notes, a drum whose pitch drops) is software rewriting the note's pitch from a timer. Every 5 ms is smooth.

Some starting points, from the demo tune (`test/fm_synth/model/song.py` has many more). An envelope is given as attack/decay/sustain/release.

| Sound | Parts |
|-------|-------|
| Kick drum | One sine, envelope 15/9/0/9; software drops its pitch from 150 Hz to 50 Hz over 60 ms |
| Snare | Noise (multiple 15, envelope 15/10/0/10) and a quieter sine |
| Hi-hat | Noise (multiple 15, envelope 15/13/0/13) through a channel whose filter passes only the top |
| Electric piano | Pairs of sines, one bending the other: a body (bender's level 70) and a short bright "tine" (bender's multiple 14, fast decay) |
| Brass | A sine that bends itself (`FB` 3) bending a second sine; attack 10 or 11 |
| Pad | Four sawtooths detuned −8, −3, 3 and 8, slow attack, in two channels placed left and right, their filters opened by an envelope |
| Wobble bass | Step 4's bass, with the filter moved by a slow sine generator on a 4 Hz note in place of the envelope |
| Guitar | Wavetable generators in channels sent to the amp; the amp's distortion asymmetric at drive 14; an amp filter as a low-pass at 4 kHz |

## 7. Every setting

A field that picks a **channel** holds the channel's number plus 1, and 0 means none. Fields that pick a note, an envelope or a node hold the number itself.

### Notes: two words at `0x000 + 2n`

| Word | Bits | Meaning |
|------|------|---------|
| 0 | 15–0 | `FREQ`, low half |
| 1 | 7–0 | `FREQ`, high half |

`FREQ` is `hz × 349.5253`, rounded (that number is 2^24 / 48,000). A table for the 128 MIDI notes is 384 bytes.

### Envelopes: two words at `0x040 + 2e`

| Word | Bits | Meaning |
|------|------|---------|
| 0 | 3–0 `AR`, 7–4 `DR`, 11–8 `SL`, 15–12 `RR` | Attack rate, decay rate, sustain level, release rate |
| 1 | 3–0 `NOTE` | The note whose key starts it |
| | 10–4 `GSRC` | A node in place of the key: it starts whenever that node goes above 0 |

Each step up in rate is a little under twice as fast. A rate of 0 never moves.

| Rate | 1 | 3 | 5 | 7 | 9 | 11 | 13 | 15 |
|------|---|---|---|---|---|----|----|----|
| Attack: time to full | 8 s | 2.5 s | 0.76 s | 0.24 s | 73 ms | 22 ms | 7 ms | 2 ms |
| Decay or release: time to fall to a third | 3 s | 1.1 s | 0.41 s | 0.15 s | 57 ms | 21 ms | 8 ms | 3 ms |

A key pressed again during a release starts the rise from where the level is, so a repeated note does not click.

### Generators: seven words at `0x100 + 8i`

| Word | Bits | Meaning |
|------|------|---------|
| 0 | 2–0 `WAVE` | 0 sine, 1 sawtooth, 2 triangle, 3 pulse, 4 noise, 5 wavetable, 6 steady (no wave: the envelope alone) |
| | 6–3 `MULT` | Its pitch is its note's times this; 0 means a half |
| | 7 `SYNC` | Its wave restarts whenever generator i − 1's does: a hard, buzzing lead sound |
| | 8 `RING` | Triangle only: turned upside down by generator i − 1: a metallic sound |
| | 9 `RESTART` | Its wave restarts when its envelope's key goes down. Set it for anything struck or plucked; clear it for pads |
| | 12–10 `FB` | It bends itself, 0 to 7: a sine grows towards a sawtooth, then noise |
| 1 | 11–0 `PW` | For the pulse wave, its width: 2048 is square |
| | 15–12 `TABLE` | For the wavetable wave, which table |
| 2 | 7–0 `LEVEL` | 0 to 255. For a generator that moves another part, how hard it moves it |
| | 15–8 `DETUNE` | Signed, fine tuning: 16 is about 7 hundredths of a semitone sharp. Two generators a few apart make a thick, slowly beating sound |
| 3 | 3–0 `NOTE` | The note its pitch comes from |
| | 8–4 `ENV` | Its envelope |
| | 12–9 `DEST` | The channel it is heard in, plus 1; 0: not heard |
| 4, 5, 6 | 6–0 `SRC` | Inputs 0, 1 and 2: the node |
| | 8–7 `WHAT` | The effect: 0 bend, 1 pitch, 2 level, 3 times |
| | 15–9 `AMT` | Signed: how much, where 32 is "all of it" |

- For **pitch**, a node at full scale with `AMT` 32 is a whole octave, so vibrato wants small numbers.
- **Noise** has a colour and not a pitch: a high note with `MULT` 15 is a hiss, a low note a rumble.
- **Sync and ring** always use the generator numbered one below, so give such a pair neighbouring numbers.
- **Wavetables** are 16 waves that software draws: 256 numbers each, one cycle, written through a second write port (your machine gives it an address: table × 256 + position). Work one out from the harmonics you want: `sample[i] = Σ amount[n] × sin(2π n i / 256)`, scaled to 16 bits. A table with many harmonics sounds rough when played high, so a sound for the whole keyboard is two or three tables, with fewer harmonics for the higher notes.

### Channels: seven words at `0x200 + 8c`

| Word | Bits | Meaning |
|------|------|---------|
| 0 | 0 `FILT` | Use the filter |
| | 1 `AMP` | Go to the amp and not to the clean mix |
| | 3–2 `SHAPE` | The kind of distortion: 0 soft (overdrive), 1 hard (fuzz), 2 fold (brighter the harder it is driven), 3 asymmetric (warmer) |
| | 7–4 `DRIVE` | 0: no distortion. 1 to 15: how hard; each 3 more doubles it |
| | 11–8 `NEXT` | A channel plus 1: the sound goes into that channel and not to the mix. Two filters in a row |
| 1 | 6–0, 14–8 | Left volume and right volume, 0 to 64. Unequal volumes place the sound to one side |
| 2 | 3–0 `LPG`, 7–4 `BPG`, 11–8 `HPG` | How much of the filter's three outputs, 0 to 15 each: low-pass (keeps the bottom), band-pass (keeps the middle), high-pass (keeps the top) |
| 3 | 10–0 `FCUT` | The cutoff: where the filter starts to cut, 30 Hz to 12 kHz |
| 4 | 3–0 `RES` | Resonance: a peak at the cutoff, 0 none to 15 nearly whistling |
| | 15–8 `FAMT` | Signed: how far the `FSRC` node moves the cutoff. 127 is nearly the whole range; negative moves it down |
| 5 | 6–0 `FSRC` | The node that moves the cutoff |
| 6 | 3–0 `SEND` | A channel plus 1 that also gets a copy of this channel's sound |
| | 15–8 `SAMT` | Signed: how much of it, where 128 is all |

| `FCUT` | 0 | 256 | 512 | 768 | 1024 | 1280 | 1536 | 1792 | 2047 |
|--------|---|-----|-----|-----|------|------|------|------|------|
| Hz | 30 | 63 | 134 | 284 | 601 | 1,271 | 2,689 | 5,689 | 12,000 |

In between, `FCUT = 2047 × ln(hz / 30) / ln(400)`. The distortion comes before the filter, so the filter can smooth it.

### The amp and the output

| Address | Name | Meaning |
|---------|------|---------|
| `0x280` | `MVOL` | Master volume: 32 is normal, 64 twice as loud |
| `0x281` | `MDIST` | The amp's distortion: bits 1–0 `SHAPE`, 7–4 `DRIVE`, as a channel's |
| `0x282` | `MCTRL` | Bit 0: use filter 0. Bit 1: use filter 1. Bit 2: put filter 1 in the echo's path |
| `0x283` | `AMPVOL` | The amp's volume in the final mix: 32 is normal |
| `0x284` | `FBAMT` | Signed: how much of the amp's output comes back, where 32,768 is all. 0: no echo |
| `0x285` | `FBDLY` | After how many samples it comes back |
| `0x286` | `FBSRC` | A node that swells `FBAMT` up and down; 0: none |
| `0x287`, `0x288` | `DLBASE` | Only if the echo's delay is kept in the machine's memory: where (section 8) |
| `0x290 + 10k` | Filter k | Five numbers `b0`, `b1`, `b2`, `a1`, `a2`, each a low word then a high byte: 24 bits, signed, where 4,194,304 means 1.0 |

**Why there is an amp.** A channel's own distortion works on that channel alone. Several notes distorted *together* make a different sound, the power chord of a rock guitar, and that needs one distortion after the notes are mixed. Send the guitar's channels to the amp and set `MDIST`.

**The amp's two filters** are general-purpose ("biquads"): the five numbers decide what each one does. A low-pass imitates a speaker cabinet; others boost the bass or the treble. The formulas are the well-known "Audio EQ Cookbook" ones, and `test/fm_synth/model/biquad.py` has them ready to use. The core does not check the numbers: wrong ones can make a filter that howls.

**The echo does three jobs**, depending on how long and how much:

| Job | `FBDLY` | `FBAMT` | Notes |
|-----|---------|---------|-------|
| Echo | Thousands of samples | About 15,000: each repeat half as loud | Filter 1 in the path as a low-pass dulls the repeats |
| Plucked string | 48,000 / the note's pitch in Hz (436 for 110 Hz) | 32,500 to 32,760: higher rings longer | Play a 5 ms burst of noise into the amp, and the echo itself becomes the string |
| Howl | As a string | 200 to 1,500, with the amp's distortion high | A guitar feeding back. Name an envelope in `FBSRC` to swell it |

There is one echo, so one job at a time. Before changing jobs, set `FBAMT` to 0 and let the amp's channels fall silent for the length of the delay. Otherwise the old sound comes round again. The delay only moves on while the amp is switched on.

### On and off: five words at `0x300`

| Address | Bits | Meaning |
|---------|------|---------|
| `0x300`, `0x301` | 15–0 each | Envelopes 0 to 15, and 16 to 31: 1 is on |
| `0x302`, `0x303` | 15–0 each | Generators 0 to 15, and 16 to 31 |
| `0x304` | 7–0 | Channels 0 to 7 |
| | 8 | The amp |

Section 4 explains them. All are 1 when the FPGA starts.

## 8. Wiring it in

For whoever adds the core to a machine.

```verilog
fm_synth #(.NN(16), .NC(8), .RDBACK(1), .NT(16), .DLEN(16), .DLMEM(1), .AW(21)) fm (
    .clk(clk), .rst(rst),
    .rate(16'd2083), .gate(fm_gate),
    .set_we(fm_wr), .set_a(reg_addr[9:0]), .set_d(reg_wdata[15:0]), .set_be(reg_be[1:0]),
    .rb_re(fm_rd), .rb_a(reg_addr[9:0]), .rb_q(fm_q),
    .wt_we(fm_wt_wr), .wt_a(reg_addr[11:0]), .wt_d(reg_wdata[15:0]),
    .out_l(fm_l), .out_r(fm_r), .out_v(fm_v),
    .mem_req(m_req), .mem_we(m_we), .mem_addr(m_addr), .mem_wdata(m_wdata),
    .mem_ack(sched_ack[FM]), .mem_rvalid(sched_rvalid[FM]), .mem_rdata(mem_rdata)
);
```

- **Registers.** A write becomes one `set_we` strobe with its byte enables. A read gives `rb_q` in the clock after `rb_re`. Wavetable writes are `wt_we`. The keys (`gate`) are a 16-bit register of your own.
- **The hex files.** The core reads `fm_synth_ucode.hex`, `fm_synth_const.hex`, `fm_synth_gtab.hex`, `fm_synth_tanh.hex` and `fm_synth_sine.hex` from `rtl/`. Add them to the project, and run simulations from a directory where they can be found: without them the core never finishes a sample.
- **The echo's delay.** `DLEN` sets its length: 2^`DLEN` samples a side. With `DLMEM` 0 it is block RAM in the core, 16 blocks at `DLEN` 14 (a third of a second). With `DLMEM` 1 it is in the machine's memory through the memory port, as one more requester on the scheduler: two reads and two writes a sample, 16-bit words, 2 × 2^`DLEN` of them starting at the word address in `DLBASE`. `DLEN` 16 is 1.37 seconds in 131,072 words. Software must write `DLBASE` and clear that memory before it raises `FBAMT`. The amp waits for its two reads, so a slow scheduler makes each sample take longer.
- **The output.** `out_l` and `out_r` go to `sigma_delta2`, to HDMI audio, or are added to `audio_engine`'s.
- **Size,** measured alone on an xc7a35t-2 at 100 MHz with `DLMEM` 1: 2,407 LUTs, 1,110 flip-flops, 3 DSP blocks, 7 RAMB36 and 10 RAMB18, 1.1 ns of slack.

## 9. Things that catch people out

- **Silence at the start.** The master volume is 0 until you write it.
- **Channel numbers are plus 1** wherever a setting picks a channel.
- **A reset** stops the envelopes and clears the filters. It does not clear the settings or the echo's delay: keep `FBAMT` at 0 across a reset.
- **A slow generator used for a wobble** needs an envelope that is up, or it does nothing.
- **Bending with a slow node changes the tone, not the pitch.** Vibrato is the pitch effect.
- **A channel with distortion is 0.6 ms behind** one without. It only matters if the same sound is in both.
- **The times and cutoffs are for 48,000 samples a second.** At another rate they scale. (The machines run at 48,008, a third of a hundredth of a semitone out.)
