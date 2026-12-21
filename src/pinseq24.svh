// Shared by decoder and sequencer. Include inside the module.
localparam [4:0] HALT=0, PIN=1, OUTM=2, DIRM=3, ODM=4, SETIO=5,
                 SHOUT=6, SHIN=7, DELAY=8, TMO=9, WAIT_EVT=10,
                 COUNT=11, LOOP=12, LDI=13, BR=14, CMPW=15, BGEW=16,
                 PULL=17, PUSH=18, BGEW_HI=19;
localparam [2:0] IDLE=0, ISSUE=1, HOLD=2, EVENT=3, FAULT=4;
localparam [3:0] F_NONE=0, F_PC=1, F_ILLEGAL=2, F_LOOP=3,
                 F_TIMEOUT=4, F_CAPTURE=5, F_COMPARE=6, F_WRAP=7, F_LOAD=8,
                 F_TX_EMPTY=9, F_RX_FULL=10;
