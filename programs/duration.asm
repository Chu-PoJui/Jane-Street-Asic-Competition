# Drive P0 high for 4 cycles then low for 3 cycles.
SETIO 0x01 0x01 4
OUTM  0x01 0x00 3
HALT HOLD
