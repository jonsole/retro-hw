# SPI byte master (spi_byte)

Status: **locked**, revision 2 (by retro-z80's request, agreed by retro68k: section 5's advice on the pins was wrong and is corrected, B6; the core is unchanged). Revision 1 (6 December 2026; Jon's design decisions in B1, reviewed and built in Vivado by both machines, and a real SD card read with it on the KS3 (B5), PR #26). Changes from here are a revision 2, by request from a machine. `rtl/spi_byte.v` implements it and passes its test. From retro68k's `fpga/rtl/sdspi.v` (main af5f366): the same shifter, clock for clock, without the registers and the select lines.

`spi_byte` clocks one byte out to an SPI device and one byte in from it, at the same time. It is all the hardware an SD card in SPI mode needs: software does the card's commands, answers and data blocks a byte at a time. It is not tied to SD cards: any SPI mode 0 device can be driven with it.

The core has no registers a CPU can reach and no select lines. The machine's wrapper keeps the data and control registers, the enable and the device selects.

## 1. Summary

| Item | Value |
|------|-------|
| Transfer | One byte each way, most significant bit first |
| SPI mode | 0: SCLK rests low, data is taken on the rising edge and changed after the falling edge |
| Speed | Half an SCLK period is `div` clocks, 2 to 255: at 100 MHz, 25 MHz down to 196 kHz |
| Start | A strobe with the byte to send |
| Result | `busy` while the byte is clocked; then `rx` holds the byte received |
| Not in the core | Registers, device selects, card start-up, commands, blocks |
| Clock domains | One |

## 2. Ports

All inputs are sampled on the rising edge of `clk`. "Strobe" means high for one clock.

| Name | Dir | Width | Meaning | Timing |
|------|-----|-------|---------|--------|
| `clk` | in | 1 | The clock | |
| `rst` | in | 1 | Reset: idle, `rx` 0xFF, SCLK low, MOSI high | Synchronous |
| `en` | in | 1 | 1: the core works. 0: nothing is clocked; a byte under way is dropped (4.3) | Level |
| `div` | in | 8 | Clocks in half an SCLK period. Below 2 acts as 2 | Level; hold it steady through a byte |
| `go` | in | 1 | Send `tx`. Ignored while `busy`, or with `en` low | Strobe |
| `tx` | in | 8 | The byte to send | With `go` |
| `busy` | out | 1 | A byte is being clocked | Register; high from the clock after `go` |
| `rx` | out | 8 | The last byte received | Register; changes in the clock `busy` falls |
| `sclk` | out | 1 | The SPI clock | Register |
| `mosi` | out | 1 | Data to the device | Register |
| `miso` | in | 1 | Data from the device | Any time; registered inside |

## 3. Parameters

None.

## 4. Behaviour

### 4.1 A byte

With `en` high and `busy` low, a `go` starts a byte. With h = max(`div`, 2):

- In the clock after `go`, `busy` is high and MOSI carries `tx`'s bit 7.
- SCLK rises h clocks after that, falls h clocks later, and so on: 8 pulses, each high for h clocks and low for h clocks between them.
- At each falling edge but the last, MOSI changes to the next bit down.
- MISO is sampled through one input register at the clock edge that drives each rising edge of SCLK, and shifted into the byte received in the clock after, most significant bit first.
- At the eighth falling edge `busy` falls and `rx` becomes the byte received. A byte takes 16 × h clocks from the clock after `go`.

MOSI keeps the last bit sent until the next byte starts.

### 4.2 Timing at the device

The device sees its data change h clocks before each rising edge (with the falling edge before it; the first bit h clocks before the first rising edge) and held until the falling edge after. It should change MISO after a falling edge. The core samples MISO at the clock edge that drives SCLK high, so MISO has half a period, h clocks, to settle, less the device's output delay and the pin and board delays out and back. At 100 MHz with `div` 2 that is 25 MHz with 20 ns in all: enough for an SD card at default speed (14 ns at most from the card), with the board's delays out of what is left. Whether a machine's board meets it at 25 MHz is that machine's to show.

### 4.3 `en`

With `en` low a `go` does nothing. `en` going low while a byte is under way drops it in the next clock: `busy` and SCLK go low, and `rx` keeps the byte it had. The device may have seen part of a byte: a machine deselects it before going on.

### 4.4 Reset

`rst` makes the core idle with `rx` 0xFF, SCLK low and MOSI high.

## 5. How a machine uses it

- A data register: a write strobes `go` with the byte; a read gives `rx` and `busy`.
- A control register with `en`, `div` and the device select lines, which the wrapper drives itself (for an SD card, active low and only while `en` is set).
- For an SD card: `div` 125 (400 kHz at 100 MHz) for the card's start-up, then 2. The card's start-up sequence, commands and blocks are software's; retro68k's spec 15 has them.
- SCLK, MOSI and MISO straight to the pins. **Do not add a register after `sclk` or `mosi`:** the core takes MISO as it raises its own `sclk`, so a clock's delay to the SCLK pin takes a clock from the device's half period (at `div` 2, 10 of its 20 ns). To keep the input's timing the same from build to build, put the core's MISO register (`miso_q`) in the input pad: in Vivado, `set_property IOB TRUE` on it.

## 6. Test plan

| Test | What it checks |
|------|----------------|
| `test/spi_byte` | The core against a mode 0 device model that puts each bit on MISO a random time after the falling edge: 4,000 random bytes each way at dividers from below the least to 255. Both bytes whole; 8 pulses a byte; each high and low time and the start to the first rising edge are h clocks; MOSI steady from before a rising edge to the falling edge after; SCLK low at rest; `rx` changing only as a byte ends; a `go` while busy or without `en` does nothing; `en` low drops a byte and the next is whole. Six deliberate faults are each caught. The device model changes MISO within half a period of the falling edge, which is the whole of what 4.2 allows |
| The machines | retro68k's SD card tests with its wrapper around this core, clock for clock as its own unit |
| `drivers.sh`, lint | As for the other cores |

## 7. Open points

| # | Point |
|---|-------|
| B1 | Jon's decisions (6 December 2026): a byte master as retro68k has, with no read-ahead or block mode in this revision; a plain SPI master, not SD-specific, with the selects and enable in the wrapper; mode 0 and most significant bit first only |
| B2 | Speed is the CPU's: a 68000 polling `busy` moves 0.3 to 0.5 MB/s. A read-ahead (a read of the data register starts the next byte) or a block mover would be a later revision |
| B3 | Size in Vivado on the KS2's part, out of context: 29 LUTs and 40 flip-flops, +4.8 ns at 100 MHz. retro68k's whole unit, with its registers, is 117 LUTs |
| B5 | retro68k's wrapper around the core matches its own unit clock for clock: 0 differences over 400,000 clocks with random bus traffic. On the KS3 it started a real card at 400 kHz and read block 0 at 25 MHz (`div` 2), so the 20 ns of 4.2 is enough on that board with that card. The KS3's internal slot is on the machine's second select line. Vivado on retro68k's part: 29 LUTs, 40 flip-flops, +5.5 ns; its full build is within a few LUTs of before |
| B6 | Revision 2. Revision 1 said to put the two outputs' registers in the pins' output cells. retro-z80 did so with a register of its own after `sclk` and `mosi`, and on the KS3 at 25 MHz a card started but its block read failed (the start token read as 0x00); at 12.5 MHz it read. The added clock on SCLK moved the card's data a clock later while the core's sampling stayed put. With `sclk` and `mosi` straight from the core, as retro68k always had them, and `miso_q` in the input pad, the same card reads at 25 MHz |
| B4 | From retro-z80's review: the MISO timing in 4.1 and 4.2 was a clock too generous as first written; corrected. retro-z80's wrapper adds a read-ahead of its own (a read of its data register starts a 0xFF byte), which the ports allow as they are: `go` from the write or the read, `tx` 0xFF for the read |
