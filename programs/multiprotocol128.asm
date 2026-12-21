# One load, repeat START. Sample the selector pins at each entry.
# P7=1 UART TX, P7=0 P6=1 SPI, P7=P6=0 I2C. Disconnect inactive peers.
# The initial release and ODM clear make previous HALT HOLD states harmless.
DIRM 255 0 1
ODM 255 0 1
BR HI 7 uart
BR HI 6 spi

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

spi:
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

uart:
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
