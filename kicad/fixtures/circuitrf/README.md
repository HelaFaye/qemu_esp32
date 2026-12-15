`stackup-present.kicad_pcb` is circuitRF's test board (potatobeanradio/circuitRF,
testdata/pcb-samples at 521fa9ce; MIT, ../../../radio/LICENSE.circuitRF). `impedance.json`
and `review.json` are circuitRF 1.10.4's `impedance --no-scope --target 50 --tol 10 --warn 20
--json` and `review --json` of it (converted with `convert --to clay`), for test_rfcheck.py
to run without circuitRF installed.
