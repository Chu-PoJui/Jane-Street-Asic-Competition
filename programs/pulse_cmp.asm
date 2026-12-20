# P0 input high pulse. P1 sends 10 ticks for width < 60, 20 otherwise.
SETIO 0x02 0 1
WAIT 0 RISE START 1
WAIT 0 FALL STOP  1
CMPW 60
BR GE long
PIN 1 1 10
PIN 1 0 1
HALT HOLD
long:
PIN 1 1 20
PIN 1 0 1
HALT HOLD
