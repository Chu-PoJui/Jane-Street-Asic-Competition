# SPDX-License-Identifier: Apache-2.0
# Sparse inputs. P0 MUST remain high for at least two sampled clocks.
# Poll while P0 is low. The timestamp starts on high sample 2, so
# elapsed = sampled_width - 1 and both comparisons compensate by one.
TMO 65536
SETIO 0x0E 0x00 1
arm:
    BR LO 0 arm
    WAIT 0 HIGH START 1
    WAIT 0 FALL STOP 1
    BGEW 119 align_long
    BGEW 59 medium
short:
    OUTM 0x0E 0x02 4
    OUTM 0x0E 0x00 1
    BR AL arm
medium:
    OUTM 0x0E 0x04 4
    OUTM 0x0E 0x00 1
    BR AL arm
align_long:
    DELAY 1
long:
    OUTM 0x0E 0x08 4
    OUTM 0x0E 0x00 1
    BR AL arm
