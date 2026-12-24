# Experiment 8C. P0 TCK, P1 TMS, P2 TDI, P3 TDO.
# Fixture has a four-bit IR, IDCODE after reset and a one-bit BYPASS.
# Preload a byte. Read back four IDCODE bytes (low first), then BYPASS.
        SETIO 7 2 6
        COUNT 5
reset:  PIN 0 1 6
        PIN 0 0 5
        LOOP reset
# TMS 0100 from Reset to Shift-DR via Idle, Select-DR, Capture-DR
        OUTM 7 0 6
        PIN 0 1 6
        OUTM 7 2 6
        PIN 0 1 6
        OUTM 7 0 6
        PIN 0 1 6
        OUTM 7 0 6
        PIN 0 1 6
# Read IDCODE LSB first. TDO changes on falling TCK.
        COUNT 8
id0:    PIN 0 0 6
        PIN 0 1 1
        SHIN 3 LSB 5
        LOOP id0
        PUSH
        COUNT 8
id1:    PIN 0 0 6
        PIN 0 1 1
        SHIN 3 LSB 5
        LOOP id1
        PUSH
        COUNT 8
id2:    PIN 0 0 6
        PIN 0 1 1
        SHIN 3 LSB 5
        LOOP id2
        PUSH
        COUNT 7
id3:    PIN 0 0 6
        PIN 0 1 1
        SHIN 3 LSB 5
        LOOP id3
        OUTM 7 2 6
        PIN 0 1 1
        SHIN 3 LSB 5
        PUSH
# Exit1-DR to Update-DR, Select-DR, Select-IR, Capture-IR, Shift-IR
        OUTM 7 2 6
        PIN 0 1 6
        OUTM 7 2 6
        PIN 0 1 6
        OUTM 7 2 6
        PIN 0 1 6
        OUTM 7 0 6
        PIN 0 1 6
        OUTM 7 0 6
        PIN 0 1 6
# Load BYPASS. Assert TMS on the fourth bit.
        OUTM 7 4 6
        PIN 0 1 6
        OUTM 7 4 6
        PIN 0 1 6
        OUTM 7 4 6
        PIN 0 1 6
        OUTM 7 6 6
        PIN 0 1 6
# Update-IR, Select-DR, Capture-DR, Shift-DR
        OUTM 7 2 6
        PIN 0 1 6
        OUTM 7 2 6
        PIN 0 1 6
        OUTM 7 0 6
        PIN 0 1 6
        OUTM 7 0 6
        PIN 0 1 6
        PULL
        COUNT 7
data:   OUTM 3 0 3
        SHOUT 2 LSB 3
        PIN 0 1 1
        SHIN 3 LSB 5
        LOOP data
        OUTM 3 2 3
        SHOUT 2 LSB 3
        PIN 0 1 1
        SHIN 3 LSB 5
        PUSH
# Update-DR then Idle. Hold TCK low.
        OUTM 7 2 6
        PIN 0 1 6
        OUTM 7 0 6
        PIN 0 1 6
        PIN 0 0 6
        HALT HOLD
