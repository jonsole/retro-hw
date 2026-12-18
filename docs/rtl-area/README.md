# RTL area savings on Xilinx 7-series

The optimised RTL uses **1,551 fewer LUTs (13.34%)** across the library, down from 11,623 to 10,072. The blitter and the two layer cores account for 707 of those LUTs. The comparison uses the same default parameters on both revisions.

[Compare the RTL changes](https://github.com/jonsole/retro-hw/compare/4a22ec4aac18ee3f0fb9249d0bad08c58d11aa72...0630a5c23ef3480573221695a451a831e527f833) · [Excel workbook](rtl-savings.xlsx) · [CSV with all resource counts](rtl-savings.csv) · [Reproduction script](measure.py)

## Resource totals

| Resource | main [4a22ec4](https://github.com/jonsole/retro-hw/commit/4a22ec4aac18ee3f0fb9249d0bad08c58d11aa72) | Optimised [0630a5c](https://github.com/jonsole/retro-hw/commit/0630a5c23ef3480573221695a451a831e527f833) | Saved | Reduction |
|---|---:|---:|---:|---:|
| LUT1–LUT6 | 11,623 | 10,072 | 1,551 | 13.34% |
| Flip-flops | 6,582 | 6,434 | 148 | 2.25% |
| CARRY4 | 990 | 831 | 159 | 16.06% |
| MUXF7 and MUXF8 | 1,592 | 815 | 777 | 48.81% |
| Estimated logic cells | 8,603 | 7,477 | 1,126 | 13.09% |
| Block RAM in 18 Kb units | 59 | 58 | 1 | 1.69% |
| DSP48 | 8 | 8 | 0 | 0% |
| RAM32M | 129 | 129 | 0 | 0% |
| Shift register primitives | 62 | 61 | 1 | 1.61% |

These totals cover **one instance of each of 20 independent tops** across all 24 Verilog files in `rtl/`. Each top was synthesised separately and flattened. The `link_port` count includes `ft232h_if` and `pi_port`. The `serial_link` count includes `slip_rx` and two instances of `fifo8`. The last four rows in the CSV show these nested modules separately for reference. Adding them again would double-count them.

A machine's result depends on its parameters, repeated instances and how the tools optimise connected logic. For example, this comparison counts one `layer_pix` instance and one `tmds_encoder` with its default DVI setting. It excludes the CPU, machine wrappers, platform logic and I/O pads. Yosys estimates logic cells using the mapped resources, so this figure overlaps the other rows.

## Changes by block

| RTL top | Main LUTs | Optimised LUTs | Saved | What changed |
|---|---:|---:|---:|---|
| [blitter](../../rtl/blitter.v) | 1,451 | 1,110 | 341 | Align the mask once, select the source window directly and share address adders across existing cycles. |
| [layer_pix](../../rtl/layer_pix.v) | 449 | 239 | 210 | Share the group load enable and the byte selector across colour depths. |
| [layer_fetch](../../rtl/layer_fetch.v) | 891 | 735 | 156 | Calculate map rows at line start and share the tile address adder. |
| [fm_synth](../../rtl/fm_synth.v) | 2,391 | 2,268 | 123 | Use spare distortion history banks for the stereo amplifier, share the accumulator adder and use the divider’s borrow bit. |
| [dmac](../../rtl/dmac.v) | 410 | 288 | 122 | Use the winning requester's index to select bus signals for four to seven requesters. |
| [raster](../../rtl/raster.v) | 1,816 | 1,719 | 97 | Select edge endpoints before subtraction and share the row adder and short-edge slope register. |
| [audio_engine](../../rtl/audio_engine.v) | 628 | 557 | 71 | Share the stereo accumulator adder and use the latest memory return for interpolation. |
| [geom](../../rtl/geom.v) | 725 | 660 | 65 | Share projection centring and saturation, and simplify negative quotient rounding. |
| [ps2_core](../../rtl/ps2_core.v) | 188 | 138 | 50 | Share a timer between transmit and receive. |
| [sprite_fetch](../../rtl/sprite_fetch.v) | 1,208 | 1,159 | 49 | Combine width rounding, precompute the deadline shift and reuse the flush toggle. |
| [serial_link](../../rtl/serial_link.v) | 152 | 104 | 48 | Count RAM and the output byte together, simplify saturation and share escape decoding. |
| [hdmi_packets](../../rtl/hdmi_packets.v) | 553 | 508 | 45 | Calculate parity on each sample read and reuse the clock regeneration subpacket. |
| [copper_engine](../../rtl/copper_engine.v) | 311 | 268 | 43 | Combine instruction lengths before advancing the program counter. |
| [tmds_encoder](../../rtl/tmds_encoder.v) | 88 | 47 | 41 | Use majority logic and prefix parity for encoding and simplify disparity updates. |
| [sigma_delta2](../../rtl/sigma_delta2.v) | 94 | 55 | 39 | Fold feedback into sign extension and update the second feedback byte in parallel. |
| [sprite_pix](../../rtl/sprite_pix.v) | 128 | 103 | 25 | Compare FIFO pointer fields directly and fold final-word rounding into the increment. |
| [link_port](../../rtl/link_port.v) | 88 | 70 | 18 | Use the detector carry, size the Pi timer to its interval and wrap the FT232H timer at eight clocks. |
| [spi_byte](../../rtl/spi_byte.v) | 34 | 30 | 4 | Select the next transmit bit with the complemented bit count. |
| [sram_ctl](../../rtl/sram_ctl.v) | 16 | 12 | 4 | Reuse registered output enable and data direction to identify reads and writes. |
| [timebase](../../rtl/timebase.v) | 2 | 2 | 0 | Kept both registered counters. The alternatives tested used two or four LUTs. |
| **Total** | **11,623** | **10,072** | **1,551** | |

## Trade-offs and timing

- The blitter uses 14 more flip-flops and HDMI packet generation uses eight more. The PCM engine alone saves 72.
- The rasteriser saves 97 LUTs and 46 CARRY4s, while its estimated logic cells rise from 1,256 to 1,317. The second-order DAC uses two extra CARRY4s.
- The FM memory layout changes the library total from 23 RAMB18 and 18 RAMB36 to 20 RAMB18 and 19 RAMB36. This saves one RAMB18 equivalent. Placement determines whether a whole tile becomes available. The supplied microcode uses ring IDs 0, 1 and 2. Custom microcode must stay within these three rings.

The library figures are pre-placement estimates. A complete Vivado build and board tests remain outstanding. Check the blitter word incrementer, raster row adder, layer address and pixel selectors, DMA grant path and SRAM pad timing in each machine.

## Verification

All 18 unit-test suites passed during the optimisation work. Make reused current outputs for unchanged targets. Verilator width lint passed with non-fatal warnings. Each measured synthesis run included a Yosys driver check.

- The blitter passed 10,236 jobs across both byte orders and the mask-disabled configuration. The final address-sharing changes passed equivalence checks including the 15-bit and 23-bit address limits.
- Six FM runs matched the Python reference over 7,200 samples. Both sprite fetch configurations matched the reference for 1,200,000 clocks each.
- The layer pixel model checked 10,140 pixels. Equivalence checks covered all four combinations of planar and tile support.
- The SRAM simulation with the DDR pad and memory models completed 8,794 reads and 8,641 writes without timing, contention or data errors.

The additional simulations and formal checks covered individual changes. Full sequential equivalence of the whole library has not been established.

## Reproduce the comparison

Use a clone containing both commits, Python 3.8 or newer and Yosys 0.52 (Git revision `fee39a328`). From the repository root, run the following commands.

```sh
python3 docs/rtl-area/measure.py -j 4 > /tmp/rtl-savings.csv
diff -u docs/rtl-area/rtl-savings.csv /tmp/rtl-savings.csv
```

The script extracts the pinned RTL and ROM files into temporary directories. It runs 48 builds and writes the CSV to standard output. The `-j` option controls parallelism. The synthesis command below shows the blitter example from each snapshot's `rtl/` directory.

```sh
yosys -p 'read_verilog blitter.v; synth_xilinx -flatten -family xc7 -noiopad -top blitter; check -assert; stat -tech xilinx'
```

The report uses the final mapped statistics for both commits. Tool versions, source lists and flattening can change the mapping, so individual measurements from intermediate commits can differ. A negative saving in the CSV means the optimised design uses more of that resource.

Run the repository checks separately with Verilator, Yosys and Icarus Verilog.

```sh
sh lint.sh
sh drivers.sh
make -C test -j4
```
