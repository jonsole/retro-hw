# Wiring in the SPI byte master

`spi_byte` clocks one byte out to an SPI device and one in from it: enough hardware for an SD card in SPI mode, with software doing the rest. The spec is `docs/spec/spi_byte.md`.

## What you write

- A data register: a write sends the byte, a read gives the byte that came back and a busy bit.
- A control register: enable, the clock divider, and your device select lines.

## A minimal instantiation

```verilog
// SDCON: bit 0 enable, bits 2-1 the two card selects, bits 15-8 the divider
// SDDATA: write a byte to send it; read {busy, the byte received}
wire sd_go = reg_wr && sel_sddata && reg_be[0];

spi_byte sd (
    .clk(clk), .rst(rst),
    .en(sd_en), .div(sd_div), .go(sd_go), .tx(reg_wdata[7:0]),
    .busy(sd_busy), .rx(sd_rx),
    .sclk(sd_sclk), .mosi(sd_mosi), .miso(sd_miso)
);
assign sd_cs0_n = !(sd_en && sd_cs0);      // the selects are yours
assign sd_cs1_n = !(sd_en && sd_cs1);
```

## A typical byte

`div` = 2 (25 MHz at 100 MHz), sending 0xA5:

```
clk      0   1   2   3   4   5   6   7   8  ...  32  33
go       1   0
busy     0   1   1   1   1   1   1   1   1  ...   1   0
sclk     0   0   0   1   1   0   0   1   1  ...   1   0
mosi     -   1   1   1   1   0   0   0   0  ...   1   1     bit 7, then bit 6, ...
rx                                                    new
```

To read a byte from the device, send 0xFF.

## Pitfalls

- **Wait for `busy` to fall** before reading `rx` or sending the next byte. A `go` while busy is ignored, not queued.
- **`div` below 2 acts as 2.** Don't change it during a byte.
- **Start an SD card slowly.** 400 kHz (`div` 125 at 100 MHz) until the card is ready, then `div` 2.
- **`en` low drops the byte under way.** Deselect the device afterwards: it may have seen part of a byte.
- **The selects are not in the core.** An SD card wants 74 clocks or more with its select high before the first command: send ten 0xFF bytes with the selects off.
- **MOSI rests at the last bit sent**, and high after reset.
- **No register between the core and the SCLK and MOSI pins.** The core samples MISO as it raises its own `sclk`; a clock's delay to the pin costs the card half its time at 25 MHz, and block reads fail. Put the core's `miso_q` in the input pad instead (`IOB TRUE` in Vivado).
