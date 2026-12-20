# P0 TX, 8N1 LSB first. Preload 1..8 bytes, then START once.
# At 60 MHz a 521-cycle bit gives ~115163 baud. No added inter-byte idle.
SETIO 1 1 1
DELAY 518
frame:
    PULL
    COUNT 8
    PIN 0 0 521
bits:
    SHOUT 0 LSB 520
    LOOP bits
    # Stop = 518 + branch + next PULL + next COUNT, or 518 + branch + 2.
    PIN 0 1 518
    BR TXNE frame
    DELAY 2
    HALT HOLD
