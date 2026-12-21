# PinSeq24 I2C write_read to 0x50, read 2 byte(s).
# P0 SDA, P1 SCL. 60 MHz nominal, 400 kHz. External pull-ups.
# Start with empty RX. Preload write bytes only. Leave queues alone while busy.
# After DONE, live RX = 1 for success, 0 for target NACK. Payload in RX FIFO.
TMO 60000
ODM 0x03 0x03 1
SETIO 0x03 0x03 1
WAIT 1 HIGH NONE 1
WAIT 0 HIGH NONE 90
PIN 0 0 90  # START
LDI TX 0xA0  # address + W
BR AL w_byte
w_next:
PULL
w_byte:
COUNT 8
w_bit:
    PIN 1 0 20
    SHOUT 0 MSB 70
    PIN 1 1 1
    WAIT 1 HIGH NONE 56
    LOOP w_bit
# Release SDA on the ninth clock and sample the target's ACK.
PIN 1 0 20
PIN 0 1 70
PIN 1 1 1
WAIT 1 HIGH NONE 53
BR HI 0 w_nack
BR TXNE w_next
DELAY 2  # replace PULL and COUNT
PIN 1 0 90  # SDA is still released
PIN 1 1 1
WAIT 1 HIGH NONE 87
PIN 0 0 90  # repeated START
LDI TX 0xA1  # address + R
COUNT 8
r_bit:
    PIN 1 0 20
    SHOUT 0 MSB 70
    PIN 1 1 1
    WAIT 1 HIGH NONE 56
    LOOP r_bit
# Release SDA on the ninth clock and sample the target's ACK.
PIN 1 0 20
PIN 0 1 70
PIN 1 1 1
WAIT 1 HIGH NONE 54
BR HI 0 r_nack
LDI TX 0x40  # 1 ACK(s) then one NACK, MSB first
receive:
COUNT 8
r_data:
    PIN 1 0 20
    PIN 0 1 70
    PIN 1 1 1
    WAIT 1 HIGH NONE 27
    SHIN 0 MSB 29
    LOOP r_data
PIN 1 0 19
PUSH
SHOUT 0 MSB 70  # controller ACK or final NACK
PIN 1 1 1
WAIT 1 HIGH NONE 54
BR HI 0 ok  # read back our released SDA
BR RXSPACE receive  # bound the loop even if SDA stays low
ok:
LDI RX 1
BR AL stop
w_nack:
DELAY 1
r_nack:
DELAY 2  # target NACK, live RX remains zero
stop:
PIN 1 0 20
PIN 0 0 70
PIN 1 1 1
WAIT 1 HIGH NONE 57
PIN 0 1 1  # STOP
WAIT 0 HIGH NONE 90
HALT RELEASE
