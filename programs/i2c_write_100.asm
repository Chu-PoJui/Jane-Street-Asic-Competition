# PinSeq24 I2C write to 0x50, read 0 byte(s).
# P0 SDA, P1 SCL. 60 MHz nominal, 100 kHz. External pull-ups.
# Start with empty RX. Preload write bytes only. Leave queues alone while busy.
# After DONE, live RX = 1 for success, 0 for target NACK. Payload in RX FIFO.
TMO 60000
ODM 0x03 0x03 1
SETIO 0x03 0x03 1
WAIT 1 HIGH NONE 1
WAIT 0 HIGH NONE 320
PIN 0 0 320  # START
LDI TX 0xA0  # address + W
BR AL w_byte
w_next:
PULL
w_byte:
COUNT 8
w_bit:
    PIN 1 0 20
    SHOUT 0 MSB 300
    PIN 1 1 1
    WAIT 1 HIGH NONE 276
    LOOP w_bit
# Release SDA on the ninth clock and sample the target's ACK.
PIN 1 0 20
PIN 0 1 300
PIN 1 1 1
WAIT 1 HIGH NONE 273
BR HI 0 w_nack
BR TXNE w_next
ok:
LDI RX 1
BR AL stop
w_nack:
DELAY 1
DELAY 2  # target NACK, live RX remains zero
stop:
PIN 1 0 20
PIN 0 0 300
PIN 1 1 1
WAIT 1 HIGH NONE 277
PIN 0 1 1  # STOP
WAIT 0 HIGH NONE 320
HALT RELEASE
