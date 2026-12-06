# Wiring in the link port

`link_port` is the link's front end for a Next with either an FT232H module or a Raspberry Pi Zero in its accelerator socket. It works out which is there and talks to it. It goes where `ft232h_if` was. The spec is `docs/spec/link_port.md`.

## What you write

- The connections you had for `ft232h_if`.
- One more pin: PI#, the socket's pin 13 (`accel_io[13]`), with a pull-up.
- `chg` into your FIFOs' clears.

## A minimal instantiation

```verilog
link_port #(.PI(1), .DET(18), .LEAD(4)) fe (
    .clk(clk), .rst(rst), .en(link_en),
    .rx_valid(fe_rx_valid), .rx_byte(fe_rx_byte), .rx_room(fe_rx_room),
    .tx_valid(fe_tx_valid), .tx_byte(fe_tx_byte), .tx_pop(fe_tx_pop), .tx_empty(fe_tx_empty),
    .pi(link_pi), .ready(link_ready), .chg(link_chg),
    .ft_rxf_n(accel_i[8]), .ft_txe_n(accel_i[9]),
    .ft_d_i(accel_i[7:0]), .ft_d_o(ft_d_o), .ft_d_oe(ft_d_oe),
    .ft_rd_n(accel_o[10]), .ft_wr_n(accel_o[11]), .ft_siwu_n(accel_o[12]),
    .pi_n(accel_i[13])
);

serial_link #(.AW(11)) link (
    .clk(clk), .rst(rst || link_chg),
    .rx_clear(rx_clear || link_chg), .tx_clear(tx_clear || link_chg),
    // ... the rest as before
);
```

## A typical byte, the Pi's mode

The Pi reads a byte (`LEAD` 4):

```
REQ (pin)   0 1 1 1 1 1 1 1 1 1 1 0 0 0 0 0 0 0 0 0 0
bus driven  - - - 1 1 1 1 1 1 1 1 1 1 1 0 0 0 0 0 0 0     two clocks after REQ: the synchroniser
ACK         0 0 0 0 0 0 0 1 1 1 1 1 1 1 1 1 1 1 1 1 0     up LEAD clocks after the byte; down once HAVE
HAVE        1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 x x x x x x     and ROOM have shown the new state LEAD clocks
```

## Pitfalls

- **Nothing works for 2^`DET` clocks after reset** (2.6 ms at 100 MHz): the core is finding out what is in the socket. `ready` says when it has. With `PI` 0 there is no wait: it is `ft232h_if` from reset.
- **Empty the FIFOs on `chg`.** A change of module leaves bytes from the old one otherwise.
- **Pull PI# up.** With nothing driving it the FT232H is picked, which is right for an FT232H and for an empty socket.
- **`LEAD` is in clocks.** 4 is 40 ns at 100 MHz. At another clock keep about 40 ns: the Pi reads all its pins in one look, and the data must be there before ACK.
- **The pin directions don't change** between the modes: 8 and 9 are always inputs, 10 to 12 always outputs.
- **`en` is the FT232H's only.** A Pi's bytes move whenever there is room and a byte; gate the FIFO side if you need the link shut.
- **One clock: 100 MHz**, because the FT232H's strobes are counted in its clocks.
- **Without the Pi's part** build with `PI` 0, or keep `ft232h_if`, which is unchanged. The two are the same, clock for clock.
- **Don't pull RD#, WR# or SIWU# down** in your constraints: before a pick they are driven high, an idle FT232H's levels.
