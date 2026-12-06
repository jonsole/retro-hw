# link_port.v with pi_port.v and ft232h_if.v, in front of serial_link.v: a
# model of the Pi with random waits at every step, the FT232H's mode beside
# a bare ft232h_if.v, and the picking of one or the other from PI#
IVERILOG ?= iverilog
VVP      ?= vvp
RTL      := ../../rtl
SRC      := tb_link_port.v $(RTL)/link_port.v $(RTL)/pi_port.v $(RTL)/ft232h_if.v $(RTL)/serial_link.v $(RTL)/slip_rx.v $(RTL)/fifo8.v

.PHONY: test
test: build/link.log build/lead1.log build/nopi.log
	@for f in $^; do grep -q '^TEST PASSED' $$f || { echo "FAILED: $$f"; exit 1; }; done
	@echo "link_port: all passed"

build/%.log: build/%.vvp
	$(VVP) -n $< | tee $@

build/link.vvp: $(SRC)
	mkdir -p build
	$(IVERILOG) -g2005 -Wall -Wno-timescale -s tb_link_port -o $@ $(SRC)
# one clock of lead (retro-spectrum's own timing at its 28 MHz) and a longer wait for PI#
# no Pi's part: ft232h_if.v alone from reset
build/nopi.vvp: $(SRC)
	mkdir -p build
	$(IVERILOG) -g2005 -Wall -Wno-timescale -Ptb_link_port.PI=0 -s tb_link_port -o $@ $(SRC)
build/lead1.vvp: $(SRC)
	mkdir -p build
	$(IVERILOG) -g2005 -Wall -Wno-timescale -Ptb_link_port.LEAD=1 -Ptb_link_port.DET=9 -s tb_link_port -o $@ $(SRC)
