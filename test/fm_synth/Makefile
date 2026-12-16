# The FM synthesiser against its model (model/fm3_model.py, the spec in
# Python): random settings, wiring, wavetables, parts on and off, and gates, every
# output sample compared. The model writes the vectors; the bench plays
# them. model/ucode.py writes the core's steps and tables (rtl/fm_synth_*.hex).
# Last, the listings in docs/guide/fm_synth.md are checked against the words
# model/guide_example.py plays.
IVERILOG ?= iverilog
VVP      ?= vvp
PYTHON   ?= python
RTL      := ../../rtl
SEEDS    := 1 2 3 4
SAMPLES  := 1200

.PHONY: test
test: $(SEEDS:%=build/seed%.log) build/seedm1.log build/seedm3.log
	@for f in $^; do grep -q '^TEST PASSED' $$f || { echo "FAILED: $$f"; exit 1; }; done
	@cd model && $(PYTHON) guide_example.py check
	@echo "fm_synth: all passed"

build/seed%.log: build/tb.vvp build/vec_%.txt
	$(VVP) -n build/tb.vvp +vec=build/vec_$*.txt | tee $@

# ... and with the delay in the bench's memory (DLMEM)
build/seedm%.log: build/tbm.vvp build/vecm_%.txt
	$(VVP) -n build/tbm.vvp +vec=build/vecm_$*.txt | tee $@

build/vecm_%.txt: model/gen_vectors.py model/fm3_model.py model/fm_synth_model.py
	mkdir -p build
	cd model && $(PYTHON) gen_vectors.py $* $(SAMPLES) ../build/vecm_$*.txt 4 mem

build/tbm.vvp: tb_fm_synth.v $(RTL)/fm_synth.v $(RTL)/fm_synth_ucode.hex
	mkdir -p build
	$(IVERILOG) -g2005 -Wall -Wno-timescale -Ptb_fm_synth.DLMEM=1 -s tb_fm_synth -o $@ tb_fm_synth.v $(RTL)/fm_synth.v

build/vec_%.txt: model/gen_vectors.py model/fm3_model.py model/fm_synth_model.py
	mkdir -p build
	cd model && $(PYTHON) gen_vectors.py $* $(SAMPLES) ../build/vec_$*.txt

$(RTL)/fm_synth_ucode.hex: model/ucode.py model/fm_synth_model.py
	cd model && $(PYTHON) ucode.py ../$(RTL)

build/tb.vvp: tb_fm_synth.v $(RTL)/fm_synth.v $(RTL)/fm_synth_ucode.hex
	mkdir -p build
	$(IVERILOG) -g2005 -Wall -Wno-timescale -s tb_fm_synth -o $@ tb_fm_synth.v $(RTL)/fm_synth.v

.PRECIOUS: build/vec_%.txt build/vecm_%.txt
