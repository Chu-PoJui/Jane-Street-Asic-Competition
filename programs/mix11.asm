# SPDX-License-Identifier: Apache-2.0
# P0 TX, P1 SCK, P2 MOSI, P3 MISO, P4 CS_n, P5 SDA, P6 SCL, P7 pulse.
# One START. Service TX and RX while busy. External pull-ups on SDA and SCL.
# P7 must idle low. Issue the next pulse only when the dispatcher is armed.
TMO 256
ODM 0x60 0x60 1
SETIO 0x77 0x71 1
arm:
    WAIT 7 RISE START 1
fall:
    WAIT 7 FALL STOP 1
    BGEW 32 finish
    BR RXSPACE choose
pressure:
    HALT RELEASE       # RX full. No byte taken. Drain, START and repeat selector.
choose:
    BGEW 24 i2c
    BGEW 16 spi
    BGEW 8 uart
    LDI RX 0xE0        # malformed short pulse consumes no TX
    BR AL receipt
finish:
    HALT RELEASE
uart:
pull_u:
    PULL
    COUNT 8
    PIN 0 0 60
u_bit:
    SHOUT 0 LSB 59
    LOOP u_bit
    PIN 0 1 60
    LDI RX 0x55
    BR AL receipt
spi:
    DELAY 1
pull_s:
    PULL
    COUNT 8
    PIN 4 0 5
s_bit:
    SHOUT 2 MSB 3
    PIN 1 1 3
    SHIN 3 MSB 5
    PIN 1 0 4
    LOOP s_bit
    PIN 2 0 3
    PIN 4 1 1
    BR AL receipt
i2c:
    DELAY 2
pull_i:
    PULL               # reserve exactly one byte even on target NACK
scl_idle:
    WAIT 6 HIGH NONE 1
sda_idle:
    WAIT 5 HIGH NONE 90
    PIN 5 0 90         # START
# Literal 0x50 + Write, MSB first. Preserve TX until the address is accepted.
    PIN 6 0 20
    PIN 5 1 70
    PIN 6 1 1
scl_first:
    WAIT 6 HIGH NONE 57
    PIN 6 0 20
    PIN 5 0 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 57
    PIN 6 0 20
    PIN 5 1 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 57
    PIN 6 0 20
    PIN 5 0 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 57
    PIN 6 0 20
    PIN 5 0 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 57
    PIN 6 0 20
    PIN 5 0 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 57
    PIN 6 0 20
    PIN 5 0 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 57
    PIN 6 0 20
    PIN 5 0 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 57
# Address ACK
    PIN 6 0 20
    PIN 5 1 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 54
    BR HI 5 nack_address
    COUNT 8
    DELAY 1
i_bit:
    PIN 6 0 20
    SHOUT 5 MSB 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 56
    LOOP i_bit
# Data ACK
    PIN 6 0 20
    PIN 5 1 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 54
    BR HI 5 nack_data
    LDI RX 0xA0
    BR AL stop
nack_address:
    LDI RX 0xA1
    BR AL stop
nack_data:
    LDI RX 0xA2
    BR AL stop
stop:
    PIN 6 0 20
    PIN 5 0 70
    PIN 6 1 1
    WAIT 6 HIGH NONE 57
    PIN 5 1 1          # STOP
    WAIT 5 HIGH NONE 90
receipt:
    PUSH
    BR AL arm
