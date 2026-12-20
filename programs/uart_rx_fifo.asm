# P0 RX, idle high, 8N1, 521 clocks/bit. Start with an empty RX FIFO.
# With no concurrent host reads, stop after 8 good frames. Enter while idle.
WAIT 0 HIGH NONE 1
frame:
    WAIT 0 FALL NONE 781
    COUNT 8
bits:
    SHIN 0 LSB 520
    LOOP bits
    # Check the synchronized stop bit. Discard the bad frame on error.
    BR LO 0 framing
    PUSH
    BR RXSPACE frame
    HALT RELEASE
framing:
    HALT RELEASE
