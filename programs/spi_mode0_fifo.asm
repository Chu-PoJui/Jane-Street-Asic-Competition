# SPI controller, mode 0, MSB first. P0 SCK, P1 MOSI, P2 MISO, P3 CS_n.
# Start with RX empty and 1..8 TX bytes. SCK = clk/16. Hold CS_n across bytes.
SETIO 0x0B 0x08 8
PIN 3 0 3
byte:
    PULL
    COUNT 7
bit:
    SHOUT 1 MSB 3
    PIN 0 1 3
    SHIN 2 MSB 5
    PIN 0 0 4
    LOOP bit
    # Eighth low phase: 1+PUSH+BR+PULL+COUNT+3 = 8, or 1+PUSH+BR+5.
    SHOUT 1 MSB 3
    PIN 0 1 3
    SHIN 2 MSB 5
    PIN 0 0 1
    PUSH
    BR TXNE byte
    DELAY 5
    PIN 3 1 1
    HALT HOLD
