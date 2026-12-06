# spi_byte.v against an SPI mode 0 device model: bytes both ways at every
# divider, the clock's shape, and what en and a go while busy do
IVERILOG ?= iverilog
VVP      ?= vvp
RTL      := ../../rtl

.PHONY: test
test: build/spi.log
	@grep -q '^TEST PASSED' $< || { echo "FAILED: $<"; exit 1; }
	@echo "spi_byte: passed"

build/spi.log: build/spi.vvp
	$(VVP) -n $< | tee $@

build/spi.vvp: tb_spi_byte.v $(RTL)/spi_byte.v
	mkdir -p build
	$(IVERILOG) -g2005 -Wall -Wno-timescale -s tb_spi_byte -o $@ $^
