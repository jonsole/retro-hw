# FM Synthesiser Hardware

A programmer's guide to `fm_synth`.

## Introduction

This guide shows you how to program the FM synthesiser to produce sounds. The major topics are:

- A brief overview of how sound is made from numbers.
- The parts of the synthesiser, and how sound flows through them.
- How to produce a simple steady tone and play it.
- How to produce more complex sounds: several notes at once, vibrato, FM tones, noise and wavetables.
- How to use the channels' distortion and filter, and the amp with its echo.
- How to keep within the time the hardware has for each sample, by switching parts on and off.
- How to produce quality sound within the hardware's limits.

Sections at the end give the register values for the notes of the equal-tempered musical scale, tables of the envelope rates, filter cutoffs and volumes, and a summary of every register.

This guide is not a tutorial on sound synthesis. A thorough one would need a far longer document. The purpose here is to point the way and to show you how to use the synthesiser's features. Making sounds takes trial and error: you set some registers, listen, change a value and listen again. You do not need the hardware for that. `test/fm_synth/model/fm3_model.py` is a model of the synthesiser in Python that makes, sample for sample, what the hardware makes.

> **NOTE:** The synthesiser is still a draft. This guide describes it as built on 16 December 2026, and details can change. It has been run in simulation and has not yet been heard on a board. The exact arithmetic is in the spec, `docs/spec/fm_synth.md`.

The sections, in order:

1. [Introducing Sound Generation](#introducing-sound-generation)
2. [The Synthesiser Hardware](#the-synthesiser-hardware)
3. [Forming and Playing a Sound](#forming-and-playing-a-sound)
4. [Producing Complex Sounds](#producing-complex-sounds)
5. [Using the Channel Effects](#using-the-channel-effects)
6. [Using the Amp](#using-the-amp)
7. [Switching Parts On and Off](#switching-parts-on-and-off)
8. [Sharing the Parts Among Instruments](#sharing-the-parts-among-instruments)
9. [Producing Quality Sound](#producing-quality-sound)
10. [The Equal-tempered Musical Scale](#the-equal-tempered-musical-scale)
11. [Envelope Rate Values](#envelope-rate-values)
12. [Filter Cutoff Values](#filter-cutoff-values)
13. [Decibel Values for Volumes and Drives](#decibel-values-for-volumes-and-drives)
14. [Register Summary](#register-summary)
15. [Definitions Used in the Listings](#definitions-used-in-the-listings)
16. [Building the Synthesiser into a Machine](#building-the-synthesiser-into-a-machine)

### Conventions Used in This Guide

- A number that starts with `0x` is hexadecimal. Any other number is decimal.
- A **register** is a 16-bit word at one of the synthesiser's 1,024 addresses. Register names are in capitals, as `MVOL`. Most registers hold several small **fields**, which have names too, as `LEVEL`. Bit 0 is a register's lowest bit. (The spec calls the registers "settings".)
- Parts are numbered from 0: note 0 to note 15, generator 0 to generator 31.
- `fm_write(register, value)` writes one register, and `fm_keys(bits)` presses and releases the keys. Your machine provides these two routines: the synthesiser has no bus of its own, and each machine decides how its software reaches the registers. The addresses in this guide are the synthesiser's own.
- A **sample** is one output value. The synthesiser makes 48,000 samples a second, each a left and a right number.
- A **tick** is one cycle of the synthesiser's clock.
- The numbered listings are one program that grows from section to section. They have been played on the model and on the synthesiser's logic in simulation. In `test/fm_synth/model`, `python guide_example.py` plays them into a sound file, and `python guide_example.py check` compares the listings in this file with the words that were played.

## Introducing Sound Generation

Sound travels through the air to your ear as a repeating pattern of changes in air pressure: a sound wave. A sound can be drawn as a graph of how the pressure changes with time. What you hear depends on the shape of the graph. The simplest shape is the sine wave of Figure 1.

```
 pressure
    +  |        .-'''-.                         .-'''-.
       |     .'         '.                   .'         '.
       |   .'             '.               .'             '.
    0  |--'-----------------'-------------'-----------------'------->  time
       |                     '.         .'
       |                       '.     .'
    -  |                         '-.-'
       |
       |<----------- one cycle ----------->|
```

*Figure 1: Sine Waveform*

Three properties of a waveform matter to the ear:

- **Frequency** is the number of cycles in a second, measured in hertz (Hz). You hear it as pitch. The A above middle C is 440 Hz. Doubling the frequency raises the pitch by one octave.
- **Amplitude** is the height of the wave. You hear it as loudness.
- **Timbre** is the shape of the wave. You hear it as the tone's colour. A sine wave is pure and dull, like a soft flute. Shapes with corners are brighter and buzzier (Figure 2).

```
   sine             sawtooth           triangle           pulse

    .-.               /|    /|            /\               +---+     +---+
   /   \             / |   / |           /  \              |   |     |   |
  /     \     /     /  |  /  |          /    \             |   |     |   |
         \   /     /   | /   |         /      \    /       |   +-----+   +-----
          '-'     /    |/    |                 \  /
                                                \/
```

*Figure 2: The Synthesiser's Simple Waveforms*

The loudness of a real instrument changes while a note sounds. A piano note is loud at once and then dies away. An organ note holds for as long as the key is down. This shape of loudness over time is called the **envelope**. The synthesiser describes an envelope with four values (Figure 3):

- The **attack** rate: how fast the level rises when the key goes down.
- The **decay** rate: how fast it then falls to the sustain level.
- The **sustain** level: the level it holds while the key stays down.
- The **release** rate: how fast it dies away when the key goes up.

```
 level
 full |          /\
      |         /  \
      |        /    \
      |       /      '-.________________________         <-- sustain level
      |      /                                  \
      |     /                                    '.
    0 |____/                                       '-.__________
           |<attack>|<decay>|<----- sustain ---->|<-- release -->|
           ^                                     ^
        key down                               key up
```

*Figure 3: An Envelope*

### Frequency Modulation

A simple wave with an envelope sounds like a simple electric organ. The synthesiser gets its richer tones by letting one wave disturb another. In **frequency modulation** (FM), the output of one generator pushes another generator backwards and forwards along its own wave as it plays. The second generator's wave is bent out of shape, and a bent wave has a brighter tone.

```
  GENERATOR A  ────── its output bends ──────►  GENERATOR B  ──────►  heard
  the modulator: not heard itself                the carrier
```

*Figure 4: One Generator Bending Another*

Two things decide the tone:

- **How hard the wave is bent.** A little bending gives a mellow tone, a lot gives a harsh one. The modulator has an envelope of its own, so the brightness can change during a note, as it does in real instruments.
- **The ratio of the two frequencies.** Whole-number ratios such as 1 to 1 or 2 to 1 give tuneful sounds: pianos, brass, basses. Other ratios such as 7 to 2 give bells and metal.

This is the method of the Yamaha sound chips of the 1980s. In this synthesiser it is one of several ways in which one part can move another.

## The Synthesiser Hardware

The synthesiser has no voices built into it. It has banks of small parts, each of which does one simple job. You program each part independently, and you make a sound by joining a few parts together.

**Table 1: The Parts of the Synthesiser**

| Part | How many | What it does | Think of it as |
|------|----------|--------------|----------------|
| Note | 16 | Holds a pitch, and has a key that is up or down | One key of a keyboard, which you can tune to any pitch |
| Envelope | 32 | Shapes loudness over time, starting when a key goes down | How a sound swells and dies away: a pluck, an organ, a slow pad |
| Generator | 32 | Makes a wave at a note's pitch, as loud as an envelope says | An oscillator: the thing that makes the tone |
| Channel | 8 | Collects generators; can distort and filter them; has a left and a right volume | One strip of a mixing desk, with effects |
| The amp | 1 | A distortion, two tone filters and an echo, shared by the channels that ask for it | A guitar amplifier with an echo pedal |
| The output | 1 | Adds everything up; has the master volume | The desk's master fader |

Figure 5 shows how the sound flows from the keys to the output.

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

*Figure 5: The Flow of Sound*

1. A key goes down. Every envelope that listens to that note starts to rise.
2. Each generator makes its wave at its note's pitch. Its envelope sets how loud it is at each moment.
3. Each generator is heard in one channel. The channel adds up its generators, then can distort them, then can filter them. Then its two volumes place the sound between left and right.
4. A channel normally goes straight to the clean mix. If it asks for the amp, it goes there instead, with the other channels that asked. They are distorted and filtered together, and the amp's echo can bring the sound back round.
5. The clean mix and the amp are added, and the master volume sets the final level.

### Joining the Parts

There are no leads between the parts. Joining is done with numbers: each part's registers name the parts it uses. "Generator 0, take your pitch from note 0 and your loudness from envelope 0, and be heard in channel 0."

A richer instrument simply uses more parts: a hi-hat is one generator, a piano six. Parts can be shared: three generators can follow one envelope, and several generators can take their pitch from one note.

### The Registers

Software controls the synthesiser through its registers.

**Table 2: The Register Map**

| Addresses | Registers | Introduced in |
|-----------|-----------|---------------|
| `0x000` to `0x01F` | The 16 notes: 2 registers each | Setting the Pitch |
| `0x040` to `0x07F` | The 32 envelopes: 2 registers each | Shaping the Loudness |
| `0x100` to `0x1FF` | The 32 generators: 8 registers each, 7 used | Setting Up the Generator |
| `0x200` to `0x23F` | The 8 channels: 8 registers each, 7 used | Setting Up the Channel |
| `0x280` to `0x288` | The output and the amp | Setting the Master Volume; Using the Amp |
| `0x290` to `0x2A3` | The amp's two tone filters: 10 registers each | The Amp's Tone Filters |
| `0x300` to `0x304` | On and off: a bit for each part | Switching Parts On and Off |

The other addresses are not used.

When the FPGA starts, every register holds 0, except the five on and off registers, in which every part's bit is 1. A reset of the synthesiser does not change the registers.

A write replaces the whole register. Where a register holds several fields, software writes them all together.

### The Keys

Each of the 16 notes has a key. `fm_keys(bits)` sets all 16 at once: bit 0 is note 0's key, and a 1 is "down". A key going down starts the envelopes that listen to that note. A key going up lets them die away.

### The Time for Each Sample

The synthesiser makes sound one sample at a time. For each sample it goes round the parts in turn and does each one's sums. It has 2,083 ticks of its clock between one sample and the next, and every part that is switched on uses some of them. When the FPGA starts, every part is on. That is fine for trying things out, and the first sections of this guide leave it so. "Switching Parts On and Off" shows you how to make room for bigger tunes.

## Forming and Playing a Sound

This section shows you how to create a simple, steady tone and play it. Many basic ideas that apply to every sound on the synthesiser are introduced here.

To produce a tone, follow these basic steps:

1. Decide which parts to use.
2. Set the note's pitch.
3. Set the envelope that shapes the loudness.
4. Set up the generator: its wave, its level, and the note, envelope and channel it uses.
5. Set up the channel's volumes.
6. Set the master volume.
7. Press the note's key.

### Deciding Which Parts to Use

The simplest sound uses one part of each kind (Figure 6). Any free parts will do, and their numbers do not have to match. This section uses number 0 of each.

```
 key 0 ──► NOTE 0 ────── pitch ──────► GENERATOR 0 ──► CHANNEL 0 ──► OUTPUT
              │                             ▲
              └── key ──► ENVELOPE 0 ── loudness
```

*Figure 6: The Parts of the Simplest Sound*

### Setting the Pitch

A note's pitch is a 24-bit number, `FREQ`, held in two registers.

**Table 3: A Note's Registers (note n)**

| Register | Address | Bits | Function |
|----------|---------|------|----------|
| `FREQ_LO` | `0x000 + 2n` | 15–0 | The low 16 bits of `FREQ` |
| `FREQ_HI` | `0x001 + 2n` | 7–0 | The high 8 bits of `FREQ` |

To find `FREQ`, multiply the frequency in Hz by 349.5253 and round to a whole number. (That number is 2^24 / 48,000: `FREQ` is the fraction of a cycle the wave moves on in one sample, in units of 2^-24.) One step of `FREQ` is 0.003 Hz.

For the A above middle C, 440 Hz:

```
 FREQ  =  440 × 349.5253  =  153,791  =  0x0258BF

 FREQ_HI = 0x0002        FREQ_LO = 0x58BF
```

```c
fm_write(NOTE(0) + FREQ_LO, 0x58BF);
fm_write(NOTE(0) + FREQ_HI, 0x0002);
```

"The Equal-tempered Musical Scale" gives `FREQ` for every note of the scale.

A note makes no sound by itself. It only holds a pitch, for the generators that name it.

### Shaping the Loudness

Each envelope has two registers. `ADSR` holds its four values, and `ENOTE` names the note whose key starts it.

**Table 4: An Envelope's Registers (envelope e)**

| Register | Address | Bits | Field | Function |
|----------|---------|------|-------|----------|
| `ADSR` | `0x040 + 2e` | 15–12 | `RR` | Release rate |
| | | 11–8 | `SL` | Sustain level |
| | | 7–4 | `DR` | Decay rate |
| | | 3–0 | `AR` | Attack rate |
| `ENOTE` | `0x041 + 2e` | 3–0 | `NOTE` | The note whose key starts it |
| | | 10–4 | `GSRC` | A part that starts it in place of the key (see "An Envelope That Starts Itself") |

Each value is a number from 0 to 15.

- **The rates.** A higher number is faster: 15 is almost instant, and each step down is a little under twice as slow. A rate of 0 never moves. "Envelope Rate Values" gives the times.
- **The sustain level.** 15 is full level and 0 is silence. With `SL` 0 the sound dies away while the key is still down, as a plucked string or a drum does.

An envelope with a quick rise that settles at two thirds of full level, for a key held down:

```
           RR     SL     DR     AR
           9      10     8      13
 ADSR  =  1001   1010   1000   1101   =  0x9A8D
```

```c
fm_write(ENV(0) + ADSR,  0x9A8D);
fm_write(ENV(0) + ENOTE, 0x0000);       /* started by note 0's key */
```

### Setting Up the Generator

Each generator has seven registers, named `GA` to `GG`. A simple tone needs three of them. The others are left at 0 for now.

**Table 5: The Generator Registers a Simple Tone Needs (generator i)**

| Register | Address | Bits | Field | Function |
|----------|---------|------|-------|----------|
| `GA` | `0x100 + 8i` | 2–0 | `WAVE` | The waveform: 0 sine, 1 sawtooth, 2 triangle, 3 pulse (the others are in "Using the Other Waveforms") |
| | | 6–3 | `MULT` | Its pitch is its note's pitch times this number. 0 means a half |
| | | 9 | `RESTART` | 1: its wave starts from the beginning each time the key goes down |
| `GC` | `0x102 + 8i` | 7–0 | `LEVEL` | How loud: 0 to 255 |
| `GD` | `0x103 + 8i` | 3–0 | `NOTE` | The note its pitch comes from |
| | | 8–4 | `ENV` | The envelope that shapes its loudness |
| | | 12–9 | `DEST` | The channel it is heard in, **plus 1**. 0: it is not heard |

For a sine wave at the note's own pitch, restarted at each key press:

```
          FB   RESTART  RING  SYNC   MULT   WAVE
          0       1      0     0      1      0
 GA  =   000      1      0     0     0001   000    =  0x0208
```

```c
fm_write(GEN(0) + GA, 0x0208);          /* sine, MULT 1, RESTART                */
fm_write(GEN(0) + GC, 0x00FF);          /* LEVEL 255: full                      */
fm_write(GEN(0) + GD, 0x0200);          /* note 0, envelope 0, DEST 1: channel 0 */
```

> **NOTE:** Wherever a field picks a channel, it holds the channel's number plus 1, and 0 means "none". Channel 0 is written as 1. Fields that pick a note or an envelope hold the number itself.

### Setting Up the Channel

A channel has seven registers. A plain channel needs two: `CCTRL`, which switches its effects, and `VOL`, which holds its two volumes.

**Table 6: The Channel Registers a Plain Channel Needs (channel c)**

| Register | Address | Bits | Field | Function |
|----------|---------|------|-------|----------|
| `CCTRL` | `0x200 + 8c` | 11–0 | | The channel's effects. 0: none |
| `VOL` | `0x201 + 8c` | 6–0 | | Left volume, 0 to 64 |
| | | 14–8 | | Right volume, 0 to 64 |

```c
fm_write(CHAN(0) + CCTRL, 0x0000);      /* no distortion, no filter   */
fm_write(CHAN(0) + VOL,   0x4040);      /* left 64, right 64: full    */
```

Unequal volumes place the sound to one side. "Decibel Values for Volumes and Drives" relates the volume numbers to loudness.

### Setting the Master Volume

`MVOL`, at `0x280`, is the volume of the whole output. 32 is the normal level, and 64 is twice as loud.

```c
fm_write(MVOL, 0x0020);                 /* 32: the normal level */
```

> **NOTE:** Nothing sounds until you write `MVOL`. It is 0 when the FPGA starts, like every other register.

One generator at full level, in a channel at full volume, uses an eighth of the output's range with `MVOL` at 32. Eight of those together just reach full scale. "Producing Quality Sound" says more about loudness.

### Playing the Note

Everything is now set, and the sound is waiting for its key.

```c
fm_keys(0x0001);                        /* note 0's key down */
```

The envelope starts its attack, and the tone is heard.

### Stopping the Note

```c
fm_keys(0x0000);                        /* every key up */
```

The envelope starts its release, and the tone dies away at the release rate. If the key goes down again before the sound has gone, the envelope rises from the level it has reached, so a repeated note does not click.

To cut a tone off at once, write 0 to the generator's `LEVEL`.

### Summary

These are the steps that produce a tone:

1. Decide which note, envelope, generator and channel to use.
2. Write the pitch to the note's `FREQ_LO` and `FREQ_HI`.
3. Write the envelope's four values to `ADSR`, and the note whose key starts it to `ENOTE`.
4. Write the generator's waveform to `GA`, its level to `GC`, and its note, envelope and channel to `GD`.
5. Write the channel's `CCTRL` and `VOL`.
6. Write `MVOL`, once.
7. Press the key with `fm_keys`, and release it to end the note.

Write a sound's registers before its key goes down. To play the next note on the same parts, only `FREQ_LO`, `FREQ_HI` and the key have to change.

### Example

```c
/* Listing 1: a single note */
fm_write(MVOL,              0x0020);    /* master volume 32                              */
fm_write(NOTE(0) + FREQ_LO, 0x58BF);    /* note 0: 440 Hz, FREQ 0x0258BF                 */
fm_write(NOTE(0) + FREQ_HI, 0x0002);
fm_write(ENV(0) + ADSR,     0x9A8D);    /* attack 13, decay 8, sustain 10, release 9     */
fm_write(ENV(0) + ENOTE,    0x0000);    /* started by note 0's key                       */
fm_write(GEN(0) + GA,       0x0208);    /* sine, MULT 1, RESTART                         */
fm_write(GEN(0) + GC,       0x00FF);    /* LEVEL 255                                     */
fm_write(GEN(0) + GD,       0x0200);    /* note 0, envelope 0, heard in channel 0        */
fm_write(CHAN(0) + CCTRL,   0x0000);    /* no effects                                    */
fm_write(CHAN(0) + VOL,     0x4040);    /* left 64, right 64                             */

fm_keys(0x0001);                        /* note 0's key down: the note starts            */
/* ... later ... */
fm_keys(0x0000);                        /* key up: it dies away                          */
```

## Producing Complex Sounds

In addition to simple tones, you can create the following kinds of more complex sound:

- Several notes at the same time.
- Thicker tones, by using several generators for one sound.
- Modulated sounds, in which one part moves another: vibrato, FM tones, tremolo.
- Sounds made from noise, or from waveforms that you draw yourself.

### Playing Several Notes at the Same Time

Each note that sounds at the same time needs parts of its own: a note register with its key, and the envelopes and generators of its sound. Set each one up as in the section before, with different part numbers, and press the keys together or one after another:

```c
fm_keys(0x0007);                        /* the keys of notes 0, 1 and 2: a chord */
```

Sounds can share a channel, where they are added together. Give a sound a channel of its own when it needs its own position between left and right, or its own distortion or filter.

### Using Several Generators for One Sound

A single generator gives a thin tone. Several generators on the same note, heard in the same channel, give a thicker one. They can share one envelope. Three fields help:

- **`MULT`** (`GA`, bits 6–3). Generators at 1, 2, 3 and 4 times the note's pitch, each quieter than the one before, add up to one richer tone, as the drawbars of an organ do.
- **`DETUNE`** (`GC`, bits 15–8). A signed number that moves the pitch slightly: 16 is about 7 hundredths of a semitone sharp, and −16 the same amount flat. Two generators a few steps apart beat slowly against each other, which gives a thick, moving sound.
- **`PW`** (`GB`, bits 11–0). The width of the pulse waveform: 2048 is a square wave, and smaller numbers give a thinner, more nasal tone.

Listing 4, in "Using the Channel Effects", builds a bass from two detuned sawtooth generators and a pulse.

### Modulating Sound

So far a generator is something you hear. Its second use is the heart of this synthesiser: **the output of one part can move another part.** A slow generator can move another's pitch up and down (vibrato). A fast one can bend another's wave so that its tone changes (FM). An envelope can open and close a filter.

To make that possible, every part that produces a value has a **node number**. Wherever a register asks "moved by what?", you give a node number.

**Table 7: Node Numbers**

| Node number | Which part | Its value |
|-------------|------------|-----------|
| 0 | Nothing | 0 |
| 1 to 32 | Generator 0 to 31: generator i is node i + 1 | Its wave, −32,768 to 32,767 |
| 33 to 64 | Envelope 0 to 31: envelope e is node e + 33 | Its level, 0 to 32,767 |
| 65 to 72 | Channel 0 to 7: channel c is node c + 65 | Its sound after its filter |
| 73 | The amp | Its output |

**Table 8: Where a Node Can Be Named**

| Field | Register | What the node does there |
|-------|----------|--------------------------|
| `SRC` | A generator's `GE`, `GF` and `GG` | Moves the generator, in one of four ways (Table 10) |
| `FSRC` | A channel's `FSRC` | Moves the filter's cutoff up and down: a sweep or a wobble |
| `GSRC` | An envelope's `ENOTE` | Starts the envelope, in place of a key |
| `FBSRC` | The amp's `FBSRC` | Swells the echo up and down |

#### A Generator's Inputs

Each generator has three inputs, A, B and C. Their registers are `GE`, `GF` and `GG`, and all three are alike.

**Table 9: A Generator's Input Registers (generator i)**

| Register | Address | Bits | Field | Function |
|----------|---------|------|-------|----------|
| `GE`, `GF`, `GG` | `0x104 + 8i`, `0x105 + 8i`, `0x106 + 8i` | 6–0 | `SRC` | The node. 0: the input is not used |
| | | 8–7 | `WHAT` | What the node does to this generator (Table 10) |
| | | 15–9 | `AMT` | How much of the node: a signed number, −64 to 63, where 32 is "all of it" |

**Table 10: What an Input Does**

| `WHAT` | Effect | What you hear | With the node at full scale and `AMT` 32 | Typical use |
|--------|--------|---------------|------------------------------------------|-------------|
| 0 | Bend | The tone changes: brighter and harsher the harder it is bent | The wave is pushed two whole cycles each way | FM: bells, electric pianos, brass, basses |
| 1 | Pitch | The pitch moves up and down | Up one octave, and down to nothing | Vibrato, sirens |
| 2 | Level | The loudness moves up and down around its own level | From silence to twice as loud | Tremolo |
| 3 | Times | The sound is multiplied by the node | The sound as it is, or upside down | A second envelope; metallic "ring modulator" sounds |

How far a generator is moved depends on two numbers together: the `AMT` of the input, and the size of the node's value. When the node is another generator, that is its `LEVEL` and its envelope. So the moving generator's `LEVEL` is the usual control for "how much".

A generator that only moves other parts is usually not heard itself: its `DEST` is 0.

If two inputs of a generator bend it, or both move its pitch or its level, their effects are added. With "times", the sound is multiplied by each node in turn.

#### Vibrato

For vibrato, a second generator moves the first one's pitch gently up and down. It runs far too slowly to be heard as a tone, so it takes its speed from a note that no key ever plays. The example gives it an envelope of its own that rises slowly, so the vibrato creeps in after the note has started, as a player would do it.

Listing 2 adds vibrato to the tone of Listing 1.

```c
/* Listing 2: vibrato */
fm_write(NOTE(15) + FREQ_LO, 0x0782);   /* note 15: 5.5 Hz, the vibrato's speed          */
fm_write(NOTE(15) + FREQ_HI, 0x0000);
fm_write(ENV(5) + ADSR,      0x8F06);   /* attack 6 (0.4 s), sustain 15, release 8       */
fm_write(ENV(5) + ENOTE,     0x0000);   /* started by note 0's key, like the tone        */
fm_write(GEN(6) + GA,        0x0208);   /* sine, MULT 1                                  */
fm_write(GEN(6) + GC,        0x0003);   /* LEVEL 3: a gentle wobble                      */
fm_write(GEN(6) + GD,        0x005F);   /* note 15, envelope 5, DEST 0: not heard        */
fm_write(GEN(0) + GE,        0x2087);   /* generator 0, input A: node 7, pitch, AMT 16   */
```

The last line is the join. Generator 6 is node 7, `WHAT` is 1 (pitch) and `AMT` is 16:

```
            AMT       WHAT     SRC
            16         1        7
 GE  =    0010000      01     0000111   =  0x2087
```

Pitch is sensitive. The depth, as a fraction of the frequency, is `LEVEL` / 256 × `AMT` / 32. Here that is 3 / 256 × 16 / 32, about half of one per cent, which is a tenth of a semitone each way.

> **NOTE:** A generator used for vibrato needs an envelope that is up. With its envelope at 0 it does nothing.

#### Frequency Modulation

For an FM tone, two sine generators play the same note, and one bends the other. Listing 3 makes a bell. Generator 1 is the modulator: it is not heard. Generator 2 is the carrier. Generator 1 runs at 7 times the note's pitch and generator 2 at twice it, and that odd pair of numbers is what makes the sound a bell and not a flute. Each has its own envelope, so the brightness dies away a little before the sound does.

```c
/* Listing 3: a bell */
fm_write(NOTE(1) + FREQ_LO, 0xCA6A);    /* note 1: C5, 523.25 Hz, FREQ 0x02CA6A          */
fm_write(NOTE(1) + FREQ_HI, 0x0002);
fm_write(ENV(1) + ADSR,     0x504F);    /* the bending: attack 15, decay 4, sustain 0    */
fm_write(ENV(1) + ENOTE,    0x0001);    /* started by note 1's key                       */
fm_write(ENV(2) + ADSR,     0x503F);    /* the sound: the same, with a slower decay, 3   */
fm_write(ENV(2) + ENOTE,    0x0001);
fm_write(GEN(1) + GA,       0x0238);    /* the modulator: sine, MULT 7                   */
fm_write(GEN(1) + GC,       0x005A);    /* LEVEL 90: how hard it bends                   */
fm_write(GEN(1) + GD,       0x0011);    /* note 1, envelope 1, not heard                 */
fm_write(GEN(2) + GA,       0x0210);    /* the carrier: sine, MULT 2                     */
fm_write(GEN(2) + GC,       0x0096);    /* LEVEL 150                                     */
fm_write(GEN(2) + GD,       0x0421);    /* note 1, envelope 2, heard in channel 1        */
fm_write(GEN(2) + GE,       0x4002);    /* input A: node 2 (generator 1), bend, AMT 32   */
fm_write(CHAN(1) + CCTRL,   0x0000);
fm_write(CHAN(1) + VOL,     0x4040);

fm_keys(0x0002);                        /* note 1's key                                  */
```

The modulator's `LEVEL` is the control that matters. With the carrier's input at `AMT` 32:

**Table 11: The Modulator's Level and the Tone**

| Modulator's `LEVEL` | Tone |
|---------------------|------|
| 0 | A pure sine |
| 30 | A little warmth |
| 60 | Mellow |
| 90 | Bright |
| 150 | Harsh |
| 255 | Very harsh |

Whole-number multiples such as `MULT` 1 and 2 give tuneful sounds: pianos, brass. Pairs like 7 and 2 give bells and metal.

> **NOTE:** Bending with a slow generator changes the tone, not the pitch. For vibrato, use the pitch effect.

A generator that bends another is best given the lower number of the two. "Producing Quality Sound" explains why.

#### Tremolo, and a Second Envelope

With `WHAT` 2 (level), a slow generator moves another's loudness up and down around its own level: tremolo. The depth is `LEVEL` / 256 × `AMT` / 32 again, where 1 would be from silence to twice as loud.

With `WHAT` 3 (times), the generator's sound is multiplied by the node. Name an envelope's node there and the generator has a second envelope. Name a generator's node and the two tones are multiplied together, which gives the metallic, clanging sound of a ring modulator.

#### A Generator That Bends Itself

`FB` (`GA`, bits 12–10) makes a generator bend itself with its own output, by 0 (not at all) to 7. As `FB` rises, a sine grows towards a sawtooth and then towards noise. It is a way to get a bright wave from one generator, and it is the "feedback" of the Yamaha chips.

#### Sync and Ring

Two more bits of `GA` tie a generator to the generator numbered one below it. Give such a pair neighbouring numbers.

- **`SYNC`** (bit 7). The generator's wave restarts whenever generator i − 1's wave does. Whatever its own pitch, it then repeats at generator i − 1's pitch: a hard, buzzing lead sound.
- **`RING`** (bit 8). For the triangle waveform only: it is turned upside down during the second half of generator i − 1's cycle: a metallic sound.

For generator 0, the generator "one below" is generator 31.

#### An Envelope That Starts Itself

An envelope normally starts when its note's key goes down. `GSRC` (`ENOTE`, bits 10–4) names a node to use in place of the key: the envelope's key counts as down whenever that node's value is above 0, and the note's own key is not used.

With a slow pulse or sine generator as its key, an envelope repeats by itself: a chopped chord, a tremolo of any shape, a rhythm that plays itself.

### Using the Other Waveforms

**Table 12: The Waveforms**

| `WAVE` | Waveform | Notes |
|--------|----------|-------|
| 0 | Sine | Pure. The usual choice for FM |
| 1 | Sawtooth | Bright and buzzy: strings, brass, basses |
| 2 | Triangle | Soft and hollow |
| 3 | Pulse | `PW` (`GB`, bits 11–0) sets its width: 2048 is a square wave, hollow like a clarinet |
| 4 | Noise | A hiss or a rumble: drums, wind, breath |
| 5 | Wavetable | A waveform that you draw. `TABLE` (`GB`, bits 15–12) picks one of 16 |
| 6 | Steady | No wave at all: the output is the envelope times `LEVEL` |

**Noise** has a colour and not a pitch. Its speed follows the generator's frequency: it takes a new random value 16 times in each cycle. A high note with `MULT` 15 is a hiss, and a low note is a rumble.

**Wavetables** are 16 waveforms that software draws. Each is one cycle of a wave, as 256 signed 16-bit numbers. They are not registers: they are written through a routine of their own, which your machine provides. In this guide it is `fm_wave(index, value)`, where the index is the table's number times 256, plus the position in the table.

To work out a table from the harmonics you want, add up a sine for each one and scale the result to 16 bits:

```
 sample[i]  =  amount[1] × sin(2π × 1 × i / 256)  +  amount[2] × sin(2π × 2 × i / 256)  +  ...
```

A table with many harmonics sounds rough when it is played high. A sound for the whole keyboard is two or three tables, with fewer harmonics in the ones for the higher notes.

**Steady** makes a generator's output follow its envelope alone, scaled by its `LEVEL`. It is for moving another part with an envelope's shape at a chosen size. Where the envelope's full size will do, name the envelope's own node and save the generator.

## Using the Channel Effects

Each channel adds up the generators heard in it. It can then pass the sum through two effects, a distortion and then a filter, before its volumes. The distortion comes first, so the filter can smooth what the distortion makes.

**Table 13: A Channel's Registers (channel c)**

| Register | Address | Bits | Field | Function |
|----------|---------|------|-------|----------|
| `CCTRL` | `0x200 + 8c` | 0 | `FILT` | 1: use the filter |
| | | 1 | `AMP` | 1: go to the amp, not to the clean mix |
| | | 3–2 | `SHAPE` | The kind of distortion |
| | | 7–4 | `DRIVE` | How hard the distortion is driven. 0: no distortion |
| | | 11–8 | `NEXT` | A channel, plus 1, that this channel's sound goes into in place of the mix |
| `VOL` | `0x201 + 8c` | 6–0, 14–8 | | Left volume and right volume, 0 to 64 |
| `FMIX` | `0x202 + 8c` | 3–0 | `LPG` | How much of the filter's low-pass output, 0 to 15 |
| | | 7–4 | `BPG` | How much of its band-pass output |
| | | 11–8 | `HPG` | How much of its high-pass output |
| `FCUT` | `0x203 + 8c` | 10–0 | | The cutoff, 0 to 2047: 30 Hz to 12 kHz |
| `FRES` | `0x204 + 8c` | 3–0 | `RES` | Resonance, 0 to 15 |
| | | 15–8 | `FAMT` | Signed: how far the `FSRC` node moves the cutoff |
| `FSRC` | `0x205 + 8c` | 6–0 | | The node that moves the cutoff |
| `CSEND` | `0x206 + 8c` | 3–0 | `SEND` | A channel, plus 1, that also gets a copy of this channel's sound |
| | | 15–8 | `SAMT` | Signed: how much of it, where 128 would be all |

### Distortion

Distortion makes a sound louder than the channel can carry and then squashes it back, which adds harmonics: the sound of an overdriven amplifier. `DRIVE` sets how hard: each 3 more doubles it, from 1 (a touch) to 15 (32 times). `SHAPE` sets how the sound is squashed.

**Table 14: The Shapes of Distortion**

| `SHAPE` | Name | Sound |
|---------|------|-------|
| 0 | Soft | Smooth overdrive |
| 1 | Hard | Fuzz |
| 2 | Fold | The wave is folded back on itself: brighter the harder it is driven |
| 3 | Asymmetric | The two halves of the wave are squashed differently: warmer |

A channel with a `DRIVE` is 0.6 milliseconds behind a channel without one. That only matters if the same sound is in both.

### The Filter

A filter removes part of a sound. The channel's filter has three outputs, and `FMIX` says how much of each to use:

- The **low-pass** output keeps what is below the cutoff and removes the bright top. This is the usual one.
- The **band-pass** output keeps what is near the cutoff: a thin, nasal sound.
- The **high-pass** output keeps what is above the cutoff: it takes the body away and leaves the fizz.

For a plain low-pass, write `0x000F` to `FMIX`. Low-pass and high-pass together (`0x0F0F`) leave a notch at the cutoff.

`FCUT` is the cutoff: where the filter starts to cut. "Filter Cutoff Values" gives it in Hz.

`RES` is the resonance: a peak at the cutoff, which gives the filter a voice of its own. Up to 3 there is hardly any peak. Each 3 more doubles it: about twice at 6, 4 times at 9, 8 times at 12 and 16 times at 15, where the filter is close to whistling by itself.

To use the filter, set `FILT` in `CCTRL`.

### Moving the Filter

A filter that stands still is a tone control. A filter that moves is one of the most recognisable sounds a synthesiser makes. `FSRC` names a node that moves the cutoff, and `FAMT` says how far: 127 is nearly the whole range upwards, and a negative number moves it down.

Listing 4 is a bass. Three generators in channel 2 make a thick raw tone: two sawtooth waves slightly out of tune with each other, and a pulse wave. The channel distorts them a little and passes them through its filter. Envelope 4 moves the filter: it flicks open at the start of each note and closes again, which is the "wow" of a synthesiser bass. The channel names the envelope's node directly, so no generator is used up for the sweep.

```c
/* Listing 4: a bass with a filter sweep */
fm_write(NOTE(2) + FREQ_LO, 0x4B18);    /* note 2: 55 Hz, FREQ 0x004B18                  */
fm_write(NOTE(2) + FREQ_HI, 0x0000);
fm_write(ENV(3) + ADSR,     0x9C4F);    /* the loudness: 15, 4, sustain 12, release 9    */
fm_write(ENV(3) + ENOTE,    0x0002);    /* started by note 2's key                       */
fm_write(ENV(4) + ADSR,     0x817F);    /* the sweep: up at once, down in 0.15 s         */
fm_write(ENV(4) + ENOTE,    0x0002);
fm_write(GEN(3) + GA,       0x0209);    /* sawtooth, MULT 1                              */
fm_write(GEN(3) + GC,       0x005A);    /* LEVEL 90                                      */
fm_write(GEN(3) + GD,       0x0632);    /* note 2, envelope 3, heard in channel 2        */
fm_write(GEN(4) + GA,       0x0209);    /* a second sawtooth                             */
fm_write(GEN(4) + GC,       0x065A);    /* LEVEL 90, DETUNE 6                            */
fm_write(GEN(4) + GD,       0x0632);
fm_write(GEN(5) + GA,       0x020B);    /* pulse, MULT 1                                 */
fm_write(GEN(5) + GB,       0x0400);    /* PW 1024: a quarter wide                       */
fm_write(GEN(5) + GC,       0x003C);    /* LEVEL 60                                      */
fm_write(GEN(5) + GD,       0x0632);
fm_write(CHAN(2) + CCTRL,   0x0051);    /* FILT; soft distortion, DRIVE 5                */
fm_write(CHAN(2) + VOL,     0x3C3C);    /* left 60, right 60                             */
fm_write(CHAN(2) + FMIX,    0x000F);    /* low-pass                                      */
fm_write(CHAN(2) + FCUT,    0x01C2);    /* 450: closed, at about 110 Hz                  */
fm_write(CHAN(2) + FRES,    0x6409);    /* RES 9; FAMT 100                               */
fm_write(CHAN(2) + FSRC,    0x0025);    /* node 37: envelope 4 opens the filter          */

fm_keys(0x0004);                        /* note 2's key                                  */
```

For a wobble in place of the sweep, name a slow sine generator in `FSRC`, set up like the vibrato generator of Listing 2 on a note of about 4 Hz.

### Sending One Channel into Another

Two fields join channels to each other.

- **`NEXT`** sends the channel's sound into another channel in place of the mix. The sound then passes through both channels' effects: two filters in a row, for a steeper cut, or a low-pass followed by a high-pass.
- **`SEND`** sends a copy of the channel's sound into another channel as well, by the amount `SAMT`. The channel itself carries on to the mix.

Send to a channel with a higher number where you can. A channel that sends to a lower-numbered channel, or to itself, is heard there one sample later. A channel that sends to itself makes a loop round its own filter: at a low `SAMT` the loop adds a second resonance, and at a high one it sings by itself.

## Using the Amp

A channel's distortion works on that channel alone. Several notes distorted *together* make a different sound: the power chord of a rock guitar. That needs one distortion after the notes are mixed, and this is what the amp is for.

A channel with the `AMP` bit set in its `CCTRL` goes to the amp and not to the clean mix. The amp adds up its channels and passes them through a distortion and then two tone filters. An echo can bring its output back to its input. The amp has a volume of its own in the final mix.

**Table 15: The Output and Amp Registers**

| Register | Address | Bits | Field | Function |
|----------|---------|------|-------|----------|
| `MVOL` | `0x280` | 7–0 | | Master volume: 32 is normal |
| `MDIST` | `0x281` | 1–0 | `SHAPE` | The amp's distortion: the shapes of Table 14 |
| | | 7–4 | `DRIVE` | How hard, as a channel's. 0: no distortion |
| `MCTRL` | `0x282` | 0 | `BQ0` | 1: use tone filter 0 |
| | | 1 | `BQ1` | 1: use tone filter 1 |
| | | 2 | `BQ1FB` | 1: tone filter 1 is in the echo's path, not after tone filter 0 |
| `AMPVOL` | `0x283` | 7–0 | | The amp's volume in the final mix: 32 is normal |
| `FBAMT` | `0x284` | 15–0 | | Signed: how much of the amp's output comes back, where 32,768 would be all. 0: no echo |
| `FBDLY` | `0x285` | 15–0 | | After how many samples it comes back: from 1 to the longest delay the machine was built with |
| `FBSRC` | `0x286` | 6–0 | | A node that swells `FBAMT` up and down. 0: none |
| `DLBASE` | `0x287`, `0x288` | | | Only when the echo's delay is kept in the machine's memory: where (see "Building the Synthesiser into a Machine") |

> **NOTE:** In `MDIST` the `SHAPE` field is in bits 1–0. In a channel's `CCTRL` it is in bits 3–2.

### The Amp's Tone Filters

The amp's two filters are general-purpose ones, of the kind called biquads. Each is set by five numbers, `b0`, `b1`, `b2`, `a1` and `a2`, and the numbers decide what it does: a low-pass that imitates a speaker cabinet, a boost of the bass or the treble, a peak. They are for a tone that is set and left. For a sweep, use a channel's filter.

Each number is 24 bits, signed, where 4,194,304 (`0x400000`) means 1.0. It takes two registers: its low 16 bits, then its high 8 bits.

**Table 16: A Tone Filter's Registers (filter k: 0 or 1)**

| Address | Holds |
|---------|-------|
| `0x290 + 10k`, `0x291 + 10k` | `b0`: low word, high byte |
| `0x292 + 10k`, `0x293 + 10k` | `b1` |
| `0x294 + 10k`, `0x295 + 10k` | `b2` |
| `0x296 + 10k`, `0x297 + 10k` | `a1` |
| `0x298 + 10k`, `0x299 + 10k` | `a2` |

The five numbers come from the well-known formulas of the "Audio EQ Cookbook". `test/fm_synth/model/biquad.py` has them ready to use.

> **WARNING:** The synthesiser does not check the five numbers. Wrong ones can make a filter that howls.

### The Echo

The amp's output can come back into its input after a delay. `FBDLY` is the length of the delay in samples, and `FBAMT` is how much comes back. The echo does three different jobs, depending on how long and how much.

**Table 17: The Three Jobs of the Echo**

| Job | `FBDLY` | `FBAMT` | Notes |
|-----|---------|---------|-------|
| Echo | Thousands of samples | About 15,000: each repeat half as loud | Tone filter 1 in the path, as a low-pass, makes each repeat duller |
| Plucked string | 48,000 / the note's frequency in Hz (436 for 110 Hz) | 32,500 to 32,760: higher rings longer | Play a 5 millisecond burst of noise into the amp, and the echo itself becomes the string |
| Howl | As a string | 200 to 1,500, with the amp's distortion high | A guitar feeding back. Name an envelope in `FBSRC` to swell it |

Listing 5 sends the bell of Listing 3 to the amp and gives it an echo. The sound comes back a quarter of a second later at a little under half the level, again and again. Tone filter 1 is placed in the echo's path as a low-pass at 2.2 kHz, so each repeat is duller than the one before, as a real echo is.

```c
/* Listing 5: an echo */
fm_write(BQ(1) + B0,     0x1874);       /* tone filter 1: a low-pass at 2.2 kHz          */
fm_write(BQ(1) + B0 + 1, 0x0001);       /*   b0 = 0x011874                               */
fm_write(BQ(1) + B1,     0x30E8);
fm_write(BQ(1) + B1 + 1, 0x0002);       /*   b1 = 0x0230E8                               */
fm_write(BQ(1) + B2,     0x1874);
fm_write(BQ(1) + B2 + 1, 0x0001);       /*   b2 = 0x011874                               */
fm_write(BQ(1) + A1,     0xF842);
fm_write(BQ(1) + A1 + 1, 0x0099);       /*   a1 = 0x99F842                               */
fm_write(BQ(1) + A2,     0x698F);
fm_write(BQ(1) + A2 + 1, 0x002A);       /*   a2 = 0x2A698F                               */
fm_write(MCTRL,          0x0006);       /* use tone filter 1, in the echo's path         */
fm_write(AMPVOL,         0x001E);       /* the amp's volume: 30                          */
fm_write(FBDLY,          0x2EE0);       /* 12,000 samples: a quarter of a second         */
fm_write(FBAMT,          0x3E00);       /* 15,872: a little under half comes back        */
fm_write(CHAN(1) + CCTRL, 0x0002);      /* the bell's channel now goes to the amp        */
```

There is one echo, so it does one job at a time. Before changing jobs, set `FBAMT` to 0 and let the amp's channels fall silent for the length of the delay. Otherwise the old sound comes round again.

The longest delay is a choice made when the synthesiser is built into the machine. As a rule it is a third of a second (16,383 samples) with the delay in the synthesiser's own memory, or 1.37 seconds (65,535 samples) with it in the machine's memory.

## Switching Parts On and Off

### Why: A Fixed Amount of Time

The synthesiser makes sound one sample at a time, 48,000 samples every second. For each sample it goes round the parts in turn and does each one's sums: it moves an envelope one step along, makes a generator's next value, runs a channel's filter once. Then it adds up what the channels and the amp made, and that is the sample.

The synthesiser is small because it does one sum at a time. Between one sample and the next it has **2,083 ticks** of its clock, and every part it visits uses some of them **whether or not that part is making any sound**. A generator that is silent still costs its 26 ticks.

If a sample's work needs more than 2,083 ticks, every sample comes late, and the music slows down and drops in pitch. So software has a fixed budget of time to spend.

### How: A Bit for Each Part

Every part has a bit that switches it on or off. The synthesiser visits only the parts that are on.

**A part that is off is frozen.** It takes no time, makes no sound and does not change. Its registers are kept. Switch it on again and it carries on from where it stopped.

**Table 18: The On and Off Registers**

| Register | Address | Bits | Switches |
|----------|---------|------|----------|
| `ENVON_LO` | `0x300` | 15–0 | Envelopes 0 to 15: bit e is envelope e |
| `ENVON_HI` | `0x301` | 15–0 | Envelopes 16 to 31: bit 0 is envelope 16 |
| `GENON_LO` | `0x302` | 15–0 | Generators 0 to 15 |
| `GENON_HI` | `0x303` | 15–0 | Generators 16 to 31 |
| `CHANON` | `0x304` | 7–0 | Channels 0 to 7 |
| | | 8 | The amp |

A 1 is on. When the FPGA starts, every part is on. That always works and you never have to think about it, but it costs 1,334 ticks with everything silent: nearly two thirds of the budget is gone before a note is played. It is fine for trying things out and for small tunes.

To use only envelopes 0 and 1, generators 0 to 2 and channel 0:

```c
fm_write(ENVON_LO, 0x0003);             /* envelopes 0 and 1    */
fm_write(ENVON_HI, 0x0000);
fm_write(GENON_LO, 0x0007);             /* generators 0, 1, 2   */
fm_write(GENON_HI, 0x0000);
fm_write(CHANON,   0x0001);             /* channel 0; no amp    */
```

That costs about 210 ticks in place of 1,334.

A write replaces a whole register, so software keeps its own copy of the five. To switch one part, it changes the bit in its copy and writes that register. One write switches a part, and the synthesiser takes it cleanly: there is no moment when a change is half made.

### Three Rules

1. **Switch on everything a sounding part needs:** a generator's envelope, the channel it is heard in, and the amp if that channel goes to the amp. Sound sent to a channel or to the amp that is off is simply lost: nothing is saved up for when it is switched on.
2. **Let a part come to rest before you switch it off.** Set a generator's `LEVEL` to 0 first. Switch an envelope off only after it has seen its key go up: frozen with its key down, it will not notice the next key press.
3. **The order is fixed:** envelopes 0 to 31, then generators 0 to 31, then channels 0 to 7, then the amp. "Producing Quality Sound" says what follows from that.

### What Each Part Costs

**Table 19: The Time Each Part Takes**

| Part | Ticks |
|------|-------|
| Making the sample: always | 106 |
| An envelope, at rest or moving | 6 |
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
| ... for each of its two tone filters in use | 74 more |

These were measured on the synthesiser's logic in simulation.

To see whether a tune fits, add up its busiest moment. For example: 16 envelopes (96), 20 generators (520) of which 8 are bent by another (64 more), 4 channels (64) all with filters (288) and one with distortion (66), and the amp with its distortion and one tone filter (274), plus the fixed 106, come to about 1,480. That fits easily.

The 75-second demonstration tune is a useful yardstick. With every part on it does not fit. With its driver switching on only the parts in use it does, with a fifth of the time to spare: its busiest moment needs 1,718 ticks, and its next busiest passage about 1,500.

### Example

The five listings use envelopes 0 to 5, generators 0 to 6, channels 0 to 2 and the amp. Listing 6 switches those on and everything else off.

```c
/* Listing 6: switching on only what the listings use */
fm_write(ENVON_LO, 0x003F);             /* envelopes 0 to 5                  */
fm_write(ENVON_HI, 0x0000);
fm_write(GENON_LO, 0x007F);             /* generators 0 to 6                 */
fm_write(GENON_HI, 0x0000);
fm_write(CHANON,   0x0107);             /* channels 0 to 2, and the amp      */
```

With all three notes sounding, the six listings together then take 680 ticks a sample at most, measured in simulation. Left on, the 56 parts they do not use would add about 890.

## Sharing the Parts Among Instruments

A tune does not want to think about part numbers. A driver is the small piece of software that hands parts out. `test/fm_synth/model/driver.py` is a working one in Python, and this is its method.

1. **An instrument is a table.** It says how many envelopes and generators one note needs, and their register values, with the part numbers left open.
2. **Keep three free lists:** notes, envelopes, generators.
3. **Key down:** take what the instrument needs from the free lists. Write the registers with the real part numbers filled in, switch the parts on, write the note's pitch, then press its key.
4. **Key up:** release the key. Wait for the sound to die away (the instrument says how long). Then set the generators' levels and inputs to 0, and point the envelopes at a note that is never played.
5. **At the driver's next timer interrupt,** switch those parts off and put them back on the free lists. The wait lets each part come to rest (rule 2 of "Switching Parts On and Off").
6. **Channels belong to the tune,** not to a note: "channel 2 is the bass, with this filter". The driver keeps a channel on while a generator that is on is heard in it and for a third of a second after, and the amp while a channel that is on goes to it or its echo is on.

Pitch that moves in a way a slow generator cannot do, such as a slide between notes or a drum whose pitch drops, is software rewriting the note's `FREQ` from a timer. Every 5 milliseconds is smooth.

**Table 20: Some Instruments to Start From**

These are from the demonstration tune (`test/fm_synth/model/song.py` has many more). An envelope is given as attack/decay/sustain/release.

| Sound | Parts |
|-------|-------|
| Kick drum | One sine, envelope 15/9/0/9. Software drops its pitch from 150 Hz to 50 Hz over 60 milliseconds |
| Snare | Noise (`MULT` 15, envelope 15/10/0/10) and a quieter sine |
| Hi-hat | Noise (`MULT` 15, envelope 15/13/0/13) through a channel whose filter passes only the top |
| Electric piano | Pairs of sines, one bending the other: a body (modulator's `LEVEL` 70) and a short bright "tine" (modulator's `MULT` 14, fast decay) |
| Brass | A sine that bends itself (`FB` 3), bending a second sine. Attack 10 or 11 |
| Pad | Four sawtooths with `DETUNE` −8, −3, 3 and 8, slow attack, in two channels placed left and right, their filters opened by an envelope |
| Wobble bass | Listing 4's bass, with the filter moved by a slow sine generator on a 4 Hz note in place of the envelope |
| Guitar | Wavetable generators in channels sent to the amp. The amp's distortion asymmetric at `DRIVE` 14. A tone filter as a low-pass at 4 kHz |

## Producing Quality Sound

This section covers the points to watch if a sound is to come out clean.

### Changing Registers While a Sound Plays

A write is used as soon as the synthesiser next reads that register, which can be in the middle of a set of writes. If you change several registers of a sound while it plays, one sample can be made from a mixture of old and new values. Write a sound's registers before its key goes down, or accept a change that takes a sample to settle.

### Starting and Restarting Notes

- A key that goes down again during a release raises the envelope from where it is. Repeated notes do not click.
- `RESTART` starts the generator's wave from its beginning at each key press. Set it for anything struck or plucked, so that every note starts the same way. Clear it for pads and other sounds that overlap themselves, where a wave jumping back to its start would click.

### The Order in Which Parts Are Worked

In each sample the synthesiser works the envelopes 0 to 31, then the generators 0 to 31, then the channels 0 to 7, then the amp. A part can only use what has already been worked in this sample. If it names a node that comes later in the order, or its own, it gets that node's value from the sample before.

That is rarely heard. But a generator bent by a higher-numbered one is bent a sample late, which changes an FM tone slightly at high pitches. Give the modulator the lower number, and send channels into higher-numbered channels.

### Loudness and Overload

One generator at `LEVEL` 255, in a channel at volume 64, uses an eighth of the output's range with `MVOL` at 32. Eight such generators at full level just reach full scale. Past that, the output is held at full scale and the peaks of the wave are cut off, which you hear as a harsh distortion.

A tune with many parts needs lower levels. Set the balance with the generators' `LEVEL` and the channels' volumes, and the overall level with `MVOL`.

### Waveforms with Many Harmonics

The synthesiser cannot produce a frequency above 24,000 Hz, half its sample rate. A harmonic that would be above it comes back down as a tone that is not in tune with the note. You hear this as roughness, mostly on high notes. Wavetables with many harmonics are the usual cause: use tables with fewer harmonics for the higher notes.

The distortions are worked at twice the sample rate to keep them clean. That is where their 0.6 millisecond delay comes from.

### The Sample Rate

The envelope times and the filter cutoffs in this guide are for 48,000 samples a second. At another rate they change in proportion. The machines run at 48,008, which is a third of a hundredth of a semitone sharp.

### Reset

A reset of the synthesiser stops the envelopes, silences the output and clears the filters. It does not change the registers or the wavetables, and it does not clear the echo's delay: keep `FBAMT` at 0 across a reset, or the old sound comes back.

## The Equal-tempered Musical Scale

Table 21 gives `FREQ` for the octave from middle C. `FREQ` is the frequency in Hz times 349.5253, rounded.

**Table 21: Equal-tempered Octave from Middle C**

| Note | MIDI number | Frequency (Hz) | `FREQ` | `FREQ_HI` | `FREQ_LO` |
|------|-------------|----------------|--------|-----------|-----------|
| C4 (middle C) | 60 | 261.63 | 91,445 | `0x0001` | `0x6535` |
| C#4 | 61 | 277.18 | 96,882 | `0x0001` | `0x7A72` |
| D4 | 62 | 293.66 | 102,643 | `0x0001` | `0x90F3` |
| D#4 | 63 | 311.13 | 108,747 | `0x0001` | `0xA8CB` |
| E4 | 64 | 329.63 | 115,213 | `0x0001` | `0xC20D` |
| F4 | 65 | 349.23 | 122,064 | `0x0001` | `0xDCD0` |
| F#4 | 66 | 369.99 | 129,322 | `0x0001` | `0xF92A` |
| G4 | 67 | 392.00 | 137,012 | `0x0002` | `0x1734` |
| G#4 | 68 | 415.30 | 145,160 | `0x0002` | `0x3708` |
| A4 | 69 | 440.00 | 153,791 | `0x0002` | `0x58BF` |
| A#4 | 70 | 466.16 | 162,936 | `0x0002` | `0x7C78` |
| B4 | 71 | 493.88 | 172,625 | `0x0002` | `0xA251` |
| C5 | 72 | 523.25 | 182,890 | `0x0002` | `0xCA6A` |

For other octaves:

- For each octave up, double `FREQ`. For each octave down, halve it.
- For any note, the frequency is 440 × 2^((m − 69) / 12) Hz, where m is the note's MIDI number.
- A table of `FREQ` for all 128 MIDI notes takes 384 bytes. A table of the top octave alone takes 36: shift it right once for each octave down.

The lowest A of a piano (27.5 Hz) is `FREQ` 9,612, and its highest C (4,186 Hz) is 1,463,116.

## Envelope Rate Values

**Table 22: Envelope Rates and Times**

| Rate | Attack: from silence to full | Decay or release: to fall to a third | ... and to a tenth |
|------|------------------------------|--------------------------------------|--------------------|
| 0 | Never moves | Never moves | |
| 1 | 7.9 s | 3.0 s | 6.9 s |
| 2 | 4.4 s | 1.8 s | 4.2 s |
| 3 | 2.5 s | 1.1 s | 2.6 s |
| 4 | 1.4 s | 0.68 s | 1.6 s |
| 5 | 0.76 s | 0.41 s | 0.95 s |
| 6 | 0.42 s | 0.25 s | 0.58 s |
| 7 | 0.24 s | 0.15 s | 0.36 s |
| 8 | 0.13 s | 94 ms | 0.22 s |
| 9 | 73 ms | 57 ms | 0.13 s |
| 10 | 40 ms | 35 ms | 80 ms |
| 11 | 22 ms | 21 ms | 49 ms |
| 12 | 12 ms | 13 ms | 30 ms |
| 13 | 6.9 ms | 7.9 ms | 18 ms |
| 14 | 3.8 ms | 4.8 ms | 11 ms |
| 15 | 2.1 ms | 2.9 ms | 6.8 ms |

- The attack rises in a straight line. The time given is from silence. An attack that starts part of the way up takes less.
- The decay and the release fall quickly at first and then more and more slowly, as natural sounds do. A decay falls towards the sustain level, and the times are for the part of the level that is above it.
- The sustain level `SL` is a fraction of full level: `SL` / 15.

## Filter Cutoff Values

**Table 23: `FCUT` and the Cutoff Frequency**

| `FCUT` | Cutoff (Hz) | `FCUT` | Cutoff (Hz) |
|--------|-------------|--------|-------------|
| 0 | 30 | 1152 | 874 |
| 128 | 44 | 1280 | 1,271 |
| 256 | 63 | 1408 | 1,849 |
| 384 | 92 | 1536 | 2,689 |
| 512 | 134 | 1664 | 3,911 |
| 640 | 195 | 1792 | 5,689 |
| 768 | 284 | 1920 | 8,275 |
| 896 | 413 | 2047 | 12,000 |
| 1024 | 601 | | |

Each 237 steps of `FCUT` double the cutoff: one octave. For a cutoff in Hz, `FCUT` = 2047 × ln(Hz / 30) / ln(400).

## Decibel Values for Volumes and Drives

Loudness is often given in decibels (dB). 6 dB less is half the size of the wave. Table 24 is for a channel's left and right volumes.

**Table 24: Decibel Values for a Channel's Volume**

| Volume | dB | Volume | dB |
|--------|----|--------|----|
| 64 | 0 | 23 | −9 |
| 57 | −1 | 16 | −12 |
| 51 | −2 | 11 | −15 |
| 45 | −3 | 8 | −18 |
| 40 | −4 | 4 | −24 |
| 36 | −5 | 2 | −30 |
| 32 | −6 | 1 | −36 |
| | | 0 | Silent |

`MVOL` and `AMPVOL` work the same way around 32: 32 is 0 dB, 16 is −6 dB, 64 is +6 dB, and 255 is the most, +18 dB.

Each step of `DRIVE` is 2 dB more.

**Table 25: The Gain of Each Drive**

| `DRIVE` | Gain | dB | `DRIVE` | Gain | dB |
|---------|------|----|---------|------|----|
| 0 | No distortion | | 8 | 6.3 | 16 |
| 1 | 1.3 | 2 | 9 | 8 | 18 |
| 2 | 1.6 | 4 | 10 | 10 | 20 |
| 3 | 2 | 6 | 11 | 13 | 22 |
| 4 | 2.5 | 8 | 12 | 16 | 24 |
| 5 | 3.2 | 10 | 13 | 20 | 26 |
| 6 | 4 | 12 | 14 | 25 | 28 |
| 7 | 5 | 14 | 15 | 32 | 30 |

## Register Summary

This section lists every register in order of address.

A field that picks a **channel** holds the channel's number plus 1, and 0 means none. Fields that pick a note or an envelope hold the number itself. A field that picks a **node** holds a node number from Table 7.

### Notes: `0x000 + 2n` (n = 0 to 15)

| Offset | Register | Bits | Field | Function |
|--------|----------|------|-------|----------|
| 0 | `FREQ_LO` | 15–0 | | `FREQ`, low 16 bits |
| 1 | `FREQ_HI` | 7–0 | | `FREQ`, high 8 bits. `FREQ` is Hz × 349.5253 |

### Envelopes: `0x040 + 2e` (e = 0 to 31)

| Offset | Register | Bits | Field | Function |
|--------|----------|------|-------|----------|
| 0 | `ADSR` | 15–12 | `RR` | Release rate, 0 to 15 |
| | | 11–8 | `SL` | Sustain level: 15 full, 0 silent |
| | | 7–4 | `DR` | Decay rate, 0 to 15 |
| | | 3–0 | `AR` | Attack rate, 0 to 15 |
| 1 | `ENOTE` | 10–4 | `GSRC` | A node in place of the key: the key counts as down while the node is above 0. 0: the note's key is used |
| | | 3–0 | `NOTE` | The note whose key starts it |

### Generators: `0x100 + 8i` (i = 0 to 31)

| Offset | Register | Bits | Field | Function |
|--------|----------|------|-------|----------|
| 0 | `GA` | 12–10 | `FB` | It bends itself, 0 to 7 |
| | | 9 | `RESTART` | Its wave restarts when its envelope's key goes down |
| | | 8 | `RING` | Triangle only: turned upside down by generator i − 1 |
| | | 7 | `SYNC` | Its wave restarts whenever generator i − 1's does |
| | | 6–3 | `MULT` | Its pitch is its note's times this. 0: a half |
| | | 2–0 | `WAVE` | 0 sine, 1 sawtooth, 2 triangle, 3 pulse, 4 noise, 5 wavetable, 6 steady |
| 1 | `GB` | 15–12 | `TABLE` | For the wavetable waveform: which table |
| | | 11–0 | `PW` | For the pulse waveform: its width. 2048 is square |
| 2 | `GC` | 15–8 | `DETUNE` | Signed, fine tuning: 16 is about 7 hundredths of a semitone sharp |
| | | 7–0 | `LEVEL` | 0 to 255. For a generator that moves another part, how hard it moves it |
| 3 | `GD` | 12–9 | `DEST` | The channel it is heard in, plus 1. 0: not heard |
| | | 8–4 | `ENV` | Its envelope |
| | | 3–0 | `NOTE` | The note its pitch comes from |
| 4, 5, 6 | `GE`, `GF`, `GG` | 15–9 | `AMT` | Inputs A, B and C. Signed: how much of the node, where 32 is all of it |
| | | 8–7 | `WHAT` | 0 bend, 1 pitch, 2 level, 3 times |
| | | 6–0 | `SRC` | The node. 0: not used |
| 7 | | | | Not used |

### Channels: `0x200 + 8c` (c = 0 to 7)

| Offset | Register | Bits | Field | Function |
|--------|----------|------|-------|----------|
| 0 | `CCTRL` | 11–8 | `NEXT` | A channel plus 1: the sound goes into that channel and not to the mix. 0: to the mix |
| | | 7–4 | `DRIVE` | 0: no distortion. 1 to 15: how hard. Each 3 more doubles it |
| | | 3–2 | `SHAPE` | 0 soft, 1 hard, 2 fold, 3 asymmetric |
| | | 1 | `AMP` | Go to the amp and not to the clean mix |
| | | 0 | `FILT` | Use the filter |
| 1 | `VOL` | 14–8 | | Right volume, 0 to 64 |
| | | 6–0 | | Left volume, 0 to 64 |
| 2 | `FMIX` | 11–8 | `HPG` | How much of the filter's high-pass output, 0 to 15 |
| | | 7–4 | `BPG` | How much of its band-pass output |
| | | 3–0 | `LPG` | How much of its low-pass output |
| 3 | `FCUT` | 10–0 | | The cutoff: 30 Hz to 12 kHz (Table 23) |
| 4 | `FRES` | 15–8 | `FAMT` | Signed: how far the `FSRC` node moves the cutoff. 127 is nearly the whole range |
| | | 3–0 | `RES` | Resonance: 0 none to 15 nearly whistling |
| 5 | `FSRC` | 6–0 | | The node that moves the cutoff |
| 6 | `CSEND` | 15–8 | `SAMT` | Signed: how much is sent, where 128 would be all |
| | | 3–0 | `SEND` | A channel plus 1 that also gets a copy of this channel's sound. 0: none |
| 7 | | | | Not used |

### The Output and the Amp: `0x280` to `0x288`

| Address | Register | Bits | Field | Function |
|---------|----------|------|-------|----------|
| `0x280` | `MVOL` | 7–0 | | Master volume: 32 is normal, 64 twice as loud |
| `0x281` | `MDIST` | 7–4 | `DRIVE` | The amp's distortion: how hard. 0: none |
| | | 1–0 | `SHAPE` | 0 soft, 1 hard, 2 fold, 3 asymmetric |
| `0x282` | `MCTRL` | 2 | `BQ1FB` | Tone filter 1 is in the echo's path |
| | | 1 | `BQ1` | Use tone filter 1 |
| | | 0 | `BQ0` | Use tone filter 0 |
| `0x283` | `AMPVOL` | 7–0 | | The amp's volume in the final mix: 32 is normal |
| `0x284` | `FBAMT` | 15–0 | | Signed: how much of the amp's output comes back, where 32,768 would be all. 0: no echo |
| `0x285` | `FBDLY` | 15–0 | | After how many samples it comes back. 0 acts as 1 |
| `0x286` | `FBSRC` | 6–0 | | A node that swells `FBAMT` up and down. 0: none |
| `0x287` | `DLBASE_LO` | 15–0 | | With the delay in the machine's memory: its word address, low 16 bits |
| `0x288` | `DLBASE_HI` | | | ... and the high bits |

### The Amp's Tone Filters: `0x290 + 10k` (k = 0 or 1)

| Offset | Holds |
|--------|-------|
| 0, 1 | `b0`: low 16 bits, then high 8 bits |
| 2, 3 | `b1` |
| 4, 5 | `b2` |
| 6, 7 | `a1` |
| 8, 9 | `a2` |

Each number is 24 bits, signed, where 4,194,304 means 1.0.

### On and Off: `0x300` to `0x304`

| Address | Register | Bits | Function |
|---------|----------|------|----------|
| `0x300` | `ENVON_LO` | 15–0 | Envelopes 0 to 15: 1 is on |
| `0x301` | `ENVON_HI` | 15–0 | Envelopes 16 to 31 |
| `0x302` | `GENON_LO` | 15–0 | Generators 0 to 15 |
| `0x303` | `GENON_HI` | 15–0 | Generators 16 to 31 |
| `0x304` | `CHANON` | 8 | The amp |
| | | 7–0 | Channels 0 to 7 |

All are 1 when the FPGA starts.

## Definitions Used in the Listings

```c
/* Your machine provides these. */
void fm_write(uint16_t reg, uint16_t value);     /* write one register                            */
void fm_keys(uint16_t bits);                     /* the 16 keys: bit n is note n's key            */
void fm_wave(uint16_t index, int16_t value);     /* a wavetable sample: table x 256 + position    */

/* A part's first register. Add one of the offsets below. */
#define NOTE(n)     (0x000 + 2 * (n))
#define ENV(e)      (0x040 + 2 * (e))
#define GEN(i)      (0x100 + 8 * (i))
#define CHAN(c)     (0x200 + 8 * (c))
#define BQ(k)       (0x290 + 10 * (k))

enum { FREQ_LO, FREQ_HI };                              /* a note's registers                     */
enum { ADSR, ENOTE };                                   /* an envelope's                          */
enum { GA, GB, GC, GD, GE, GF, GG };                    /* a generator's                          */
enum { CCTRL, VOL, FMIX, FCUT, FRES, FSRC, CSEND };     /* a channel's                            */
enum { B0 = 0, B1 = 2, B2 = 4, A1 = 6, A2 = 8 };        /* a tone filter's: the low word of each  */

#define MVOL        0x280
#define MDIST       0x281
#define MCTRL       0x282
#define AMPVOL      0x283
#define FBAMT       0x284
#define FBDLY       0x285
#define FBSRC       0x286
#define DLBASE_LO   0x287
#define DLBASE_HI   0x288
#define ENVON_LO    0x300
#define ENVON_HI    0x301
#define GENON_LO    0x302
#define GENON_HI    0x303
#define CHANON      0x304

/* Node numbers */
#define GEN_NODE(i)   (1 + (i))
#define ENV_NODE(e)   (33 + (e))
#define CHAN_NODE(c)  (65 + (c))
#define AMP_NODE      73
```

## Building the Synthesiser into a Machine

This section is for whoever adds the synthesiser to a machine.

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
- **Size,** measured alone on an xc7a35t-2 at 100 MHz with `DLMEM` 1: 1,942 LUTs, 1,083 flip-flops, 3 DSP blocks, 7 RAMB36 and 10 RAMB18, 0.8 ns of slack.
