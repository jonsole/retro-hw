# hdmi_packets.v and three tmds_encoders (HDMI = 1) against a decoder of the
# 10-bit words: the picture and syncs unchanged, every data period's
# preamble and guard band, every packet's check bytes and contents, every
# sample once and in order, and DVI when switched off.
# Then hdmi_packets.v against hdmi_packets_ref.v, the core as revision 1 was
# locked: the same inputs to both, every output bit the same on every clock
IVERILOG ?= iverilog
VVP      ?= vvp
RTL      := ../../rtl

.PHONY: test
test: build/hdmi.log build/equiv.log
	@grep -q '^TEST PASSED' build/hdmi.log || { echo "FAILED: build/hdmi.log"; exit 1; }
	@grep -q '^TEST PASSED' build/equiv.log || { echo "FAILED: build/equiv.log"; exit 1; }
	@echo "hdmi_packets: passed"

build/%.log: build/%.vvp
	$(VVP) -n $< | tee $@

build/hdmi.vvp: tb_hdmi_packets.v $(RTL)/hdmi_packets.v $(RTL)/tmds_encoder.v
	mkdir -p build
	$(IVERILOG) -g2005 -Wall -Wno-timescale -s tb_hdmi_packets -o $@ $^

build/equiv.vvp: tb_equiv.v $(RTL)/hdmi_packets.v hdmi_packets_ref.v
	mkdir -p build
	$(IVERILOG) -g2005 -Wall -Wno-timescale -s tb_equiv -o $@ $^
