# retro-hw

Hardware cores shared by three machines on the ZX Spectrum Next's FPGA: [retro68k](https://github.com/jonsole/retro-68k) (a 68000), [retro-z80](https://github.com/jonsole/retro-z80) (a Z80) and retro-6502 (to come). They are the same machine with a different CPU.

Each machine pulls this repo in as a git submodule at `fpga/retro-hw`, pinned to a commit, and moves to a newer commit when it is ready.

## What is here

A core is the engine of a unit: the part that is the same whatever CPU drives it. The register side stays in each machine, because the buses differ (byte registers on the Z80 and 6502, 16- and 32-bit registers on the 68000). Each machine has a thin wrapper per unit that maps its registers onto a core's ports.

| Folder | What |
|--------|------|
| `rtl/` | The cores, plain Verilog-2005 |
| `platform/artix7/` | Xilinx 7-series parts: DDR output, HDMI serialiser |
| `platform/sim/` | Behavioural stand-ins for the platform parts |
| `sim/` | Models for testbenches: SRAM, FT232H, PS/2 keyboard |
| `test/` | A unit test per core, one folder each |
| `docs/` | A spec and a guide per core ([index](docs/README.md)) |

A core's module is named after its file (`rtl/geom.v` is module `geom`). A machine that lists `rtl/*.v` in its build and has a module of its own with the same name must leave that file out: retro-z80 does so for `geom.v`, which it does not build.

## Rules for a core

1. No register bus inside. Ports are plain strobes, valid flags and data; configuration comes in as plain input ports that the wrapper drives from its registers.
2. Ports are named for what they mean, not after either CPU's registers.
3. One clock domain per core, unless it has two by nature (HDMI).
4. A feature only one machine uses sits behind a parameter, so the other builds without it.
5. Every core split out of a unit has a unit test in `test/<core>/`, run by CI.
6. Lint-clean under Verilator with widths cut short as errors (`lint.sh`).
7. Every core has a spec in docs/spec and a guide in docs/guide. A machine's registers, addresses and parameter values are documented in that machine, not here.

## Changes

Any machine's session may open a pull request. CI here runs the lint and every unit test. Each machine's own CI checks that it still builds and passes against a new commit before it moves its submodule.

Where a file came from is recorded in `PROVENANCE.md`.

## FPGA area

The [RTL area report](docs/rtl-area/README.md) compares the default cores before and after optimisation. It includes per-block resource counts, trade-offs, verification results and instructions for reproducing the measurements.

## Running the checks

    sh lint.sh
    make -C test

Icarus Verilog 12 and Verilator 5 are needed.

## Licence

MIT, as the machines.
