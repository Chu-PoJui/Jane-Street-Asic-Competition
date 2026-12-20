# Host loads TX with start. 60 MHz nominal. 521 clocks/bit, 8N1.
SETIO 1 1 1
DELAY 520
COUNT 8
PIN 0 0 521
data:
    SHOUT 0 LSB 520
    LOOP data
PIN 0 1 521
HALT HOLD
