# SPDX-License-Identifier: Apache-2.0
# One fresh OpenSTA process per PVT. No activity propagates across corners.
if {[catch {
  set root $::env(PINSEQ12_INPUT)
  read_liberty [file join $root $::env(PINSEQ12_LIB)]
  read_verilog [file join $root gate_level_netlist.v]
  link_design tt_um_pj_pinseq24
  read_sdc [file join $root design.sdc]
  read_spef [file join $root design.spef]
  report_parasitic_annotation -report_unannotated > parasitics.rpt
  foreach name $::env(PINSEQ12_WINDOWS) {
    set source [expr {$name eq "repeat" ? "SPI" : $name}]
    read_saif -scope dut [file join .. .. saif "$source.saif"]
    report_activity_annotation -report_unannotated > "$name.annotation"
    report_power -digits 9 > "$name.rpt"
  }
  puts "Completed all activity windows."
} msg]} {
  puts stderr "OpenSTA failed  $msg"
  exit 1
}
