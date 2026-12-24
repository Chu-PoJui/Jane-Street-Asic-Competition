# 60 MHz, one externally powered device on P0. External pull-up.
# Start with empty RX. Presence width is retained in elapsed.
# No presence -> F_TIMEOUT. Read ROM 33h is for a single target.
        TMO 6000
        ODM 1 1 1
        SETIO 1 0 1
        DELAY 29999
        PIN 0 1 1
        WAIT 0 HIGH NONE 1
        WAIT 0 FALL START 1
        TMO 18000
        WAIT 0 HIGH STOP 1
        DELAY 30000
        LDI TX 0x33
        COUNT 8
write:  PIN 0 0 360
        SHOUT 0 LSB 3600
        PIN 0 1 419
        LOOP write
        COUNT 8
# A read slot starts low for 3 us. SHIN issues at 14 us.
# Seven regular slots and one shortened tail pay for PUSH and LOOP.
read:   PIN 0 0 180
        PIN 0 1 660
        SHIN 0 LSB 3540
        PIN 0 0 180
        PIN 0 1 660
        SHIN 0 LSB 3540
        PIN 0 0 180
        PIN 0 1 660
        SHIN 0 LSB 3540
        PIN 0 0 180
        PIN 0 1 660
        SHIN 0 LSB 3540
        PIN 0 0 180
        PIN 0 1 660
        SHIN 0 LSB 3540
        PIN 0 0 180
        PIN 0 1 660
        SHIN 0 LSB 3540
        PIN 0 0 180
        PIN 0 1 660
        SHIN 0 LSB 3540
        PIN 0 0 180
        PIN 0 1 660
        SHIN 0 LSB 3538
        PUSH
        LOOP read
        HALT RELEASE
