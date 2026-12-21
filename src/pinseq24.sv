// Single-issue, completion-PC core. All host signals are synchronous to clk.
// Explicit FIFO instructions share the event timeout. GPIO input is asynchronous.
`default_nettype none
module pinseq24 #(parameter BANKED = 1) (
    input wire clk, input wire rst_n,
    input wire clear_i, load_i, extended_i, input wire [23:0] word_i,
    input wire start_i, input wire [7:0] tx_i,
    input wire [7:0] tx_head_i,
    input wire tx_valid_i, rx_ready_i,
    output wire tx_pop_o, rx_push_o,
    input wire [7:0] pin_i,
    output wire [7:0] pin_o, output wire [7:0] pin_oe,
    output wire busy_o, output reg done_o, output reg [3:0] fault_o,
    output reg [6:0] pc, output reg [7:0] rx, output reg [23:0] elapsed
);
    `include "pinseq24.svh"
    reg [2:0] state;
    reg [7:0] words;
    reg [15:0] remaining, timeout_m1;
    reg [7:0] tx, lc, val, dir, od, pad_data, pad_enable;
    reg [23:0] stamp, tstart;
    reg start_valid, width_valid, cmp_valid, lt, eq;
    (* async_reg = "true" *) reg [7:0] ff1, sync_q;
    reg [7:0] prev_q;
    wire [23:0] ins;
    wire [4:0] op = ins[23:19];
    wire [2:0] p = ins[18:16];
    wire [7:0] mask = ins[18:11], data = ins[10:3];
    wire [1:0] event_sel = ins[15:14], cap_sel = ins[13:12];
    wire [2:0] cond = ins[15:13];
    // BGEW keeps all 13 threshold bits. Opcode 19 supplies the high target bit.
    wire width_branch = op==BGEW || op==BGEW_HI;
    wire [6:0] target = {width_branch ? (op==BGEW_HI) : ins[6], ins[5:0]};
    wire [7:0] onehot = 8'b1 << p;
    wire sample = sync_q[p];
    wire rising = sample && !prev_q[p];
    wire falling = !sample && prev_q[p];
    wire matched = event_sel==0 ? !sample : event_sel==1 ? sample :
                   event_sel==2 ? rising : falling;
    // All wait types use the same EVENT state and TMO budget. A transfer
    // becoming possible on the last allowed sample takes priority over timeout.
    wire blocked = (op==WAIT_EVT && !matched) ||
                   (op==PULL && ins[0] && !tx_valid_i) ||
                   (op==PUSH && ins[0] && !rx_ready_i);
    wire [15:0] duration_m1 = op==DELAY ? ins[15:0] :
                       (op>=OUTM && op<=SETIO) ? {13'b0,ins[2:0]} :
                       (op==PIN || op==SHOUT || op==SHIN || op==WAIT_EVT)
                       ? {4'b0,ins[11:0]} : 16'd0;
    wire branch_yes = cond==0 || (cond==1 && !lt) || (cond==2 && lt) ||
                      (cond==3 && eq) || (cond==4 && sample) || (cond==5 && !sample) ||
                      (cond==6 && tx_valid_i) || (cond==7 && rx_ready_i);
    wire jump = (op==BR && branch_yes) || (op==LOOP && lc>1) ||
                (width_branch && elapsed >= {11'b0,ins[18:6]});
    // Include the carry when checking fall-through at PC 127. Only a valid
    // candidate can update the PC, including on completion of a timed operation.
    wire [7:0] sequential = {1'b0,pc} + 8'd1;
    wire [6:0] candidate = jump ? target : sequential[6:0];
    wire past_end = jump ? ({1'b0,target} >= words) : (sequential >= words);
    assign busy_o = state==ISSUE || state==HOLD || state==EVENT;
    assign pin_oe = rst_n ? pad_enable : 8'b0;
    assign pin_o = pad_data;
    wire full = words[7] || (!extended_i && words[6]);
    wire append = state==IDLE && load_i && !start_i && !clear_i && rst_n && !full;

    // Validate the whole instruction before any visible action. Reserved bits zero.
    reg illegal;
    always @* begin
        case (op)
            HALT,PULL,PUSH: illegal = |ins[18:1];
            PIN,SHOUT,SHIN: illegal = |ins[14:12];
            OUTM,DIRM,ODM,SETIO,BGEW: illegal=0;
            BGEW_HI: illegal=!extended_i;
            DELAY,TMO,CMPW: illegal=|ins[18:16];
            WAIT_EVT: illegal=cap_sel==3;
            COUNT: illegal=|ins[18:8];
            LOOP: illegal=(|ins[18:7]) || (ins[6] && !extended_i);
            LDI: illegal=|ins[17:8];
            BR: illegal=(|ins[12:7]) || (ins[6] && !extended_i) ||
                        ((cond!=4 && cond!=5) && p!=0);
            default: illegal=1;
        endcase
    end
    reg [3:0] trap;
    always @* begin
        trap = F_NONE;
        if (state==IDLE && ((load_i && start_i) || (load_i && full))) trap=F_LOAD;
        else if (state==IDLE && start_i && words==0) trap=F_PC;
        else if (busy_o && start_valid && stamp==tstart) trap=F_WRAP;
        else if (state==ISSUE || state==EVENT) begin
            if ({1'b0,pc} >= words) trap=F_PC;
            else if (illegal) trap=F_ILLEGAL;
            else if ((op==COUNT && ins[7:0]==0) || (op==LOOP && lc==0)) trap=F_LOOP;
            else if ((op==CMPW || width_branch) && !width_valid) trap=F_COMPARE;
            else if (op==BR && cond>=1 && cond<=3 && !cmp_valid) trap=F_COMPARE;
            else if (op==WAIT_EVT && cap_sel==2 && !start_valid) trap=F_CAPTURE;
            else if (op!=HALT && past_end) trap=F_PC;
            else if (op==PULL && !ins[0] && !tx_valid_i) trap=F_TX_EMPTY;
            else if (op==PUSH && !ins[0] && !rx_ready_i) trap=F_RX_FULL;
            else if (blocked &&
                      ((state==ISSUE && timeout_m1==0) || (state==EVENT && remaining<=1)))
                trap=F_TIMEOUT;
        end
    end

    // Compute logical state first. Pad FFs sample that same next state,
    // so no extra output cycle is introduced. Unselected bits are preserved.
    reg [7:0] val_d, dir_d, od_d;
    wire tx_bit = ins[15] ? tx[7] : tx[0];
    always @* begin
        val_d=val; dir_d=dir; od_d=od;
        case (op)
            PIN: val_d=(val & ~onehot) | ({8{ins[15]}} & onehot);
            SHOUT: val_d=(val & ~onehot) | ({8{tx_bit}} & onehot);
            OUTM: val_d=(val & ~mask) | (data & mask);
            DIRM: dir_d=(dir & ~mask) | (data & mask);
            ODM: od_d=(od & ~mask) | (data & mask);
            SETIO: begin val_d=data; dir_d=mask; end
            default: begin end
        endcase
    end
    wire action = (state==ISSUE || state==EVENT) && trap==F_NONE && op!=HALT && !blocked;
    // A stalled or faulting instruction must not consume or deposit a byte.
    assign tx_pop_o  = action && op==PULL;
    assign rx_push_o = action && op==PUSH;

    // The instruction arrays have no reset tree. words is the validity bound.
    // Both variants fetch combinationally and retire branches in one cycle.
    generate
        if (!BANKED) begin : flat
            reg [23:0] mem [0:127];
            always @(posedge clk)
                if (append) mem[words[6:0]] <= word_i;
            assign ins = mem[pc];
        end else begin : banks
            reg [23:0] lower [0:63];
            reg [23:0] upper [0:63];
            // Update the selected bank's local address on the SAME edge as
            // the architectural PC. The other bank holds its address.
            reg [5:0] lo_addr, hi_addr;
            wire finish = state==HOLD && remaining==1;
            wire step_pc = finish || (action && duration_m1==0);
            wire [6:0] fetch_pc = finish ? sequential[6:0] : candidate;
            always @(posedge clk) begin
                if (append && !words[6]) lower[words[5:0]] <= word_i;
                if (append &&  words[6]) upper[words[5:0]] <= word_i;
                if (!rst_n || clear_i || (state==IDLE && start_i)) begin
                    lo_addr <= 0;
                    hi_addr <= 0;
                end else if (step_pc) begin
                    if (fetch_pc[6]) hi_addr <= fetch_pc[5:0];
                    else             lo_addr <= fetch_pc[5:0];
                end
            end
            assign ins = pc[6] ? upper[hi_addr] : lower[lo_addr];
        end
    endgenerate
    always @(posedge clk) begin
        if (!rst_n) begin
            ff1<=0; sync_q<=0; prev_q<=0; stamp<=0;
        end else begin
            ff1<=pin_i; sync_q<=ff1; prev_q<=sync_q; stamp<=stamp+1'b1;
        end
    end
    always @(posedge clk) begin
        if (!rst_n || clear_i) begin
            state<=IDLE; words<=0; pc<=0; done_o<=0; fault_o<=F_NONE;
            tx<=0; rx<=0; lc<=0; remaining<=0; timeout_m1<=16'hffff;
            val<=0; dir<=0; od<=0; pad_data<=0; pad_enable<=0;
            tstart<=0; elapsed<=0; start_valid<=0; width_valid<=0;
            cmp_valid<=0; lt<=0; eq<=0;
        end else if (trap!=F_NONE) begin
            state<=FAULT; fault_o<=trap; dir<=0; pad_enable<=0; done_o<=0;
        end else if (state==IDLE) begin
            if (append) begin
                words<=words+1'b1; done_o<=0; dir<=0; pad_enable<=0;
            end else if (start_i) begin
                state<=ISSUE; pc<=0; done_o<=0; tx<=tx_i; rx<=0; lc<=0;
                remaining<=0; timeout_m1<=16'hffff; elapsed<=0;
                start_valid<=0; width_valid<=0; cmp_valid<=0;
            end
        end else if (state==HOLD) begin
            remaining<=remaining-1'b1;
            if (remaining==1) begin pc<=pc+1'b1; state<=ISSUE; end
        end else if (state==ISSUE || state==EVENT) begin
            if (op==HALT) begin
                done_o<=1; state<=IDLE;
                if (!ins[0]) begin dir<=0; pad_enable<=0; end
            end else if (blocked) begin
                state<=EVENT;
                remaining<=state==ISSUE ? timeout_m1 : remaining-1'b1;
            end else if (action) begin
                remaining<=duration_m1;
                if (duration_m1!=0) state<=HOLD;
                else begin pc<=candidate; state<=ISSUE; end
                if (op>=PIN && op<=SHOUT) begin
                    val<=val_d; dir<=dir_d; od<=od_d;
                    pad_data<=val_d & ~od_d;
                    pad_enable<=dir_d & ~(od_d & val_d);
                end
                case (op)
                    PULL: tx<=tx_head_i;
                    SHOUT: tx<=ins[15] ? {tx[6:0],1'b0} : {1'b0,tx[7:1]};
                    SHIN: rx<=ins[15] ? {rx[6:0],sample} : {sample,rx[7:1]};
                    LDI: if (ins[18]) rx<=ins[7:0]; else tx<=ins[7:0];
                    COUNT: lc<=ins[7:0];
                    LOOP: lc<=lc-1'b1;
                    TMO: timeout_m1<=ins[15:0];
                    WAIT_EVT: begin
                        if (cap_sel==1) begin
                            tstart<=stamp; start_valid<=1; width_valid<=0; cmp_valid<=0;
                        end else if (cap_sel==2) begin
                            elapsed<=stamp-tstart; start_valid<=0; width_valid<=1; cmp_valid<=0;
                        end
                    end
                    CMPW: begin
                        lt<=elapsed<{8'b0,ins[15:0]}; eq<=elapsed=={8'b0,ins[15:0]}; cmp_valid<=1;
                    end
                    default: begin end
                endcase
            end
        end
    end
endmodule
`default_nettype wire
