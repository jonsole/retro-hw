# Link port (link_port, pi_port)

Status: **locked**, revision 1 (6 December 2026; Jon's design decisions in L1, reviewed by retro-z80 and built in Vivado by both machines (L6), and run on the KS3 over a Pi and WiFi by both machines (L2), PR #27). Changes from here are a revision 2, by request from a machine. `rtl/link_port.v` and `rtl/pi_port.v` implement it and pass their test. The Pi's handshake and the detection are retro-spectrum's (`fpga/rtl/link/pi_port.v`, `serial_link.v` and its spec `docs/spec/pi-link.md`, approved 30 November 2026, branch `ks3-pi-link` 4c9fb39), which has run on a KS3 over WiFi.

The Next's accelerator socket holds either an FT232H module or a Raspberry Pi Zero, on the same pins. `link_port` is the link's front end for both: it finds out which is there from one pin, PI#, and puts the FT232H's interface ([ft232h_if](ft232h_if.md)) or the Pi's (`pi_port`) between the pins and the link's FIFOs ([serial_link](serial_link.md)). It takes `ft232h_if`'s place in a machine. Everything above the byte pipe (escapes, control commands, frames) is unchanged, and so is the PC's side but for where it connects: a relay on the Pi carries the same bytes over the network.

A machine without the Pi's part builds it with `PI` = 0, or keeps `ft232h_if` as it is.

## 1. Summary

| Item | Value |
|------|-------|
| Front ends | An FT232H in asynchronous FIFO mode, or a Raspberry Pi: 8 data lines and a four-phase handshake led by the Pi |
| Picked by | PI#, steady for 2^`DET` clocks: low the Pi, high the FT232H |
| After reset | Neither, with the pins at rest, until PI# has been steady that long |
| A change of pick | `chg` for a clock: the machine empties its FIFOs |
| The Pi's speed | Each byte waits for both sides. The handshake allows about 2 MB/s; the Pi and its network are slower |
| Clock domains | One; the pins are asynchronous and are synchronised inside |

## 2. Ports

### 2.1 `link_port`

The byte stream's ports are `ft232h_if`'s, and so are the pins', with one more.

| Name | Dir | Width | Meaning | Timing |
|------|-----|-------|---------|--------|
| `clk` | in | 1 | The clock: 100 MHz (the FT232H's timing counts its clocks) | |
| `rst` | in | 1 | Reset: no front end picked | Synchronous |
| `en` | in | 1 | 0: nothing read from or written to an FT232H (`ft232h_if`'s `en`). The Pi's part does not use it | Level |
| `rx_valid`, `rx_byte` | out | 1, 8 | A byte from the PC | Strobe |
| `rx_room` | in | 1 | Room behind for a byte | Level |
| `tx_valid`, `tx_byte` | in | 1, 8 | A byte waits to go to the PC | Level |
| `tx_pop` | out | 1 | It has gone | Strobe |
| `tx_empty` | in | 1 | No bytes wait behind (for the FT232H's send-immediate) | Level |
| `pi` | out | 1 | The Pi's front end is picked | Register |
| `ready` | out | 1 | A front end is picked | Register |
| `chg` | out | 1 | The pick changed: empty the FIFOs | Strobe |
| `ft_rxf_n` | in | 1 | The FT232H's RXF#; the Pi's DIR (1: the Pi writes) | Asynchronous |
| `ft_txe_n` | in | 1 | TXE#; the Pi's REQ | Asynchronous |
| `ft_d_i`, `ft_d_o`, `ft_d_oe` | in, out, out | 8, 8, 1 | D7–D0 | |
| `ft_rd_n` | out | 1 | RD#; the Pi's ACK | Register |
| `ft_wr_n` | out | 1 | WR#; the Pi's HAVE (a byte waits for the Pi) | Register |
| `ft_siwu_n` | out | 1 | SIWU#; the Pi's ROOM (a byte from the Pi can be taken) | Register |
| `pi_n` | in | 1 | PI#: held low by a Pi, never driven by an FT232H. Pull it up at the pin | Asynchronous |

On the Next `accel_io[7:0]` are D7–D0, 8 to 12 are RXF#, TXE#, RD#, WR# and SIWU#, and 13 is PI#: the Pi's GPIO of the same numbers.

### 2.2 `pi_port`

The Pi's front end alone: `clk`, `rst`; `dir_a`, `req_a`, `d_i`, `d_o`, `d_oe`, `ack`, `have`, `room`; and the byte stream's `rx_valid`, `rx_byte`, `rx_room`, `tx_valid`, `tx_byte`, `tx_pop` as above.

## 3. Parameters

| Name | Default | Meaning |
|------|---------|---------|
| `PI` | 1 | 0: no Pi's part and no picking are built. The core is `ft232h_if` alone, clock for clock from reset: `ready` is always 1, `pi` 0, `chg` never, and `pi_n` is not used |
| `DET` | 18 | Log2 of the clocks PI# must be steady: 2.6 ms at 100 MHz |
| `LEAD` | 4 | Clocks the Pi's data is on the pins before ACK rises, and HAVE and ROOM are steady before ACK falls: 40 ns at 100 MHz (`pi_port`'s parameter) |

## 4. Behaviour

### 4.1 Picking

PI# goes through two flip-flops. After reset no front end is picked: D7–D0 are not driven, RD#, WR# and SIWU# are high (an idle FT232H's levels), and no byte moves. The level of PI# is timed; when it has stayed the same for 2^`DET` clocks, that front end is picked and `ready` rises.

After that, PI# must read the other way for 2^`DET` clocks without a break to change the pick. When it does, `chg` is high for one clock, both front ends are in reset for that clock, and the machine empties both FIFOs with it, as a power-on would. The first pick after a reset does not strobe `chg`.

The front end not picked is held in reset. The pins are the picked one's; in the Pi's mode RD#, WR# and SIWU# carry ACK, HAVE and ROOM. Before a pick the pins are driven at an idle FT232H's levels by the FT232H's part held in reset, so a machine's constraints must not pull RD#, WR# or SIWU# another way.

A Pi whose relay is already running sees ACK high for those 2^`DET` clocks after an FPGA reset. The relay looks at ACK before anything else and waits for it to fall, so it starts no byte then.

### 4.2 The FT232H

As [ft232h_if](ft232h_if.md), unchanged: with an FT232H picked the pins and the bytes are those of `ft232h_if` alone, every clock.

### 4.3 The Pi's handshake

Four phases, the Pi leading, one byte each. DIR and REQ are synchronised (two flip-flops).

| Phase | The Pi writes a byte (DIR 1) | The Pi reads a byte (DIR 0) |
|---|---|---|
| Before | ROOM is 1. The Pi drives D7–D0 | HAVE is 1. The Pi's data pins are inputs |
| 1 | REQ to 1 | REQ to 1 |
| 2 | The byte is taken from the pins and passed on, and ACK rises, when there is room behind | The oldest byte waiting is driven onto D7–D0 when there is one; ACK rises `LEAD` clocks later |
| 3 | REQ to 0 | The Pi reads D7–D0, then REQ to 0 |
| 4 | ACK falls | The bus is let go and the byte is popped; ACK falls |

- **A request before its time waits.** A write with no room behind, or a read with no byte waiting, is not answered until there is room or a byte: ACK stays low, and nothing is taken or driven. (HAVE can fall without the Pi if the machine empties its transmit FIFO.)
- **The bus.** D7–D0 are driven only from the clock a read's REQ is seen with a byte waiting until the clock its REQ is seen low. The Pi changes DIR only with REQ and ACK both low, turns its pins to inputs before DIR goes to 0, and drives them only after ACK has fallen with DIR at 1, so the two never drive at once.
- **ACK's fall.** After REQ falls there are two clocks for the pop to reach the FIFO and its flags to follow, then `LEAD` clocks with HAVE and ROOM showing the state after this byte, then ACK falls. So the Pi can read ACK, HAVE and ROOM in one look at its pins and trust a HAVE or ROOM that says no. Either may rise at any time, as the machine pushes or pops.
- **HAVE and ROOM** are `tx_valid` and `rx_room` a clock late, and 0 in reset.
- **A byte's time:** about 2 + 2 + `LEAD` + 2 clocks for a write and `LEAD` more for a read, besides the Pi's own steps: with `LEAD` 4 about 0.5 µs, some 2 MB/s for the handshake alone.

### 4.4 Reset

`rst` un-picks: section 4.1's start. The machine resets its FIFOs itself.

## 5. How a machine uses it

- In `ft232h_if`'s place: the same connections, plus `pi_n` to the socket's pin 13 with a pull-up, and `chg` or-ed into the FIFOs' clears (`serial_link`'s `rx_clear` and `tx_clear`) and its decoder's reset.
- `pi` and `ready` for a status register, if wanted.
- The pins' directions never change with the mode, so the top level's pin buffers stay as they are.
- On the Pi: retro-spectrum's relay (`tools/zxrelay`), which holds PI# low, runs the handshake and carries the bytes to one TCP client. On the PC: the machine's bridge with a TCP link to it.
- Timing: `pi_n`, RXF# and TXE# are asynchronous inputs; the outputs are registers.

## 6. Test plan

| Test | What it checks |
|------|----------------|
| `test/link_port` | With `serial_link` behind. **The Pi:** a model of the Pi runs the handshake with random waits at every step (none, up to 90 ns, up to 0.9 µs), both ways, against FIFOs that fill and run empty, taking its leave from HAVE and ROOM as it reads them with ACK low: 120,000 bytes. Every byte through once and in order each way; never both ends on the bus; the byte on the pins `LEAD` clocks before ACK rises and gone as it falls; HAVE and ROOM never falling within `LEAD` clocks of ACK's fall, and never saying yes falsely then; the Pi never left waiting. Then a Pi that asks without leave, which is made to wait and loses nothing. **The FT232H:** 200,000 clocks beside a bare `ft232h_if` on the same random pins: the same pins and bytes every clock. **Picking:** nothing driven or moved before the first pick; a glitch on PI# shorter than the time changes nothing, before the first pick and after; a change strobes `chg` once and the FIFOs are empty. Two builds: `LEAD` 4 with `DET` 6, and `LEAD` 1 with `DET` 9. **`PI` 0:** a third build, beside a bare `ft232h_if` from the clock reset ends, 200,000 clocks, with PI# high and low. Twelve deliberate faults are each caught |
| `test/serial` | `ft232h_if` and `serial_link` as before, unchanged |
| The machines | retro-z80 on the KS2 (an FT232H) and the KS3 (the Pi, over WiFi, with its bridge's TCP link); Vivado gates on both |

## 7. Open points

| # | Point |
|---|-------|
| L1 | Jon's decisions (6 December 2026): retro-spectrum's Pi port moves into retro-hw; one new core holds both front ends, the detection and the pin switch; the lead times keep about 40 ns at 100 MHz, as a parameter in clocks (retro-spectrum's is one clock of 28 MHz, 35 ns); after reset neither front end works until PI# has been steady, where retro-spectrum starts as an FT232H |
| L2 | On a board, 6 December 2026: retro-z80's full machine on the KS3 with `PI` 1 (at 92ea5a3, whose Pi mode is this one's), its bridge reaching it through the relay on a Pi Zero W over WiFi. A control command reset the board; the bridge attached, read registers and memory back, and detached; a program was uploaded in one frame with nothing sent again, and ran. After the board was powered off part way and the Pi rebooted, a new connection worked at once, which covers the Pi seeing ACK high until the pick. Then retro68k's KS3 build with `PI` 1: a reset command over WiFi, and its boot ROM's whole report back the same way (183 bytes, its 4 MB RAM test and a pass). Not yet: the KS2 on the board with its FT232H at `PI` 0 (its full build meets timing, and its serial simulation matches `ft232h_if`'s) |
| L3 | Size: L6 for Vivado. With `PI` 0 it is `ft232h_if`'s own: 21 logic cells and 37 flip-flops in Yosys |
| L4 | The Pi's relay and the bridge's TCP link are retro-spectrum's and each machine's, not retro-hw's |
| L5 | Closed: with `PI` 0 nothing waits. The core is `ft232h_if` from reset, so a machine's simulations start as before (retro-z80's request) |
| L6 | retro-z80's review (6 December 2026): the handshake is retro-spectrum's state for state, and with `LEAD` 1 its timing exactly; 40 ns suits the relay, which reads the data only after it sees ACK. Vivado, out of context at 100 MHz, 82 LUTs and 96 flip-flops with the Pi's part, +6.4 ns or better on both parts (retro68k's gate agrees); at 86baf81 with `PI` 0, 20 LUTs and 35 flip-flops, `ft232h_if`'s own, and retro-z80's serial simulation finishes at the same moment as with `ft232h_if` |
