# SPDX-License-Identifier: Apache-2.0
# PinSeq24. Keep P0 low during startup. Drive only P1..P3.
# On each sampled high pulse, emit one four-clock response.
TMO 65536
SETIO 0x0E 0x00 1
arm:
    WAIT 0 RISE START 1
    WAIT 0 FALL STOP 1
    BGEW 120 align_long
    BGEW 60 medium
short:
    OUTM 0x0E 0x02 4
    OUTM 0x0E 0x00 1
    BR AL arm
medium:
    OUTM 0x0E 0x04 4
    OUTM 0x0E 0x00 1
    BR AL arm
align_long:
    DELAY 1              # Match the second comparison on the other two paths.
long:
    OUTM 0x0E 0x08 4
    OUTM 0x0E 0x00 1
    BR AL arm
