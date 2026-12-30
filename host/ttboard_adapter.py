# SPDX-License-Identifier: Apache-2.0
"""Tiny Tapeout MicroPython adapter. Requires selected project and working
clock/reset. Hardware use awaits a fabricated chip; see docs/bringup.md.
"""
import time
from pinseq_host import Host


class BoardTransport:
    def __init__(self, tt, settle_us=100):
        if settle_us < 1:
            raise ValueError("settle_us must be positive")
        self.tt = tt
        self.us = settle_us

    def write_ui(self, value):
        self.tt.ui_in = value

    def read_uo(self):
        return int(self.tt.uo_out.value)

    def settle(self):
        time.sleep_us(self.us)


def connect_after_select(tt, clock_hz=1_000_000, settle_us=100):
    """Reset selected project, release RP2 bidirectional outputs and start host.
    This destroys volatile program and queue contents. Default slow clock
    is for first bring-up, not the 60 MHz timing demonstrations.
    """
    if clock_hz <= 0 or settle_us < 1 or clock_hz * settle_us < 4_000_000:
        raise ValueError("settle interval must cover at least four project clocks")
    tt.uio_oe_pico.value = 0
    tt.ui_in = 0
    tt.reset_project(True)
    tt.clock_project_PWM(clock_hz)
    time.sleep_us(max(settle_us, 1000))
    tt.reset_project(False)
    time.sleep_us(max(settle_us, 1000))
    return Host(BoardTransport(tt, settle_us))
