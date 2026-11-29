# Target the requested FCLK divider from an optimized, unplaced netlist.
if {$argc ni {3 4}} {error "usage: reroute_layered.tcl project-directory output-directory clock-divisor ?layered|frontier|frontier8|orbit_resident?"}
set project [file normalize [lindex $argv 0]]
set out [file normalize [lindex $argv 1]]
set div [lindex $argv 2]
set name [expr {$argc>=4 ? [lindex $argv 3] : "layered"}]
if {$name ni {layered frontier frontier8 orbit_resident}} {error "unrecognized overlay"}
if {![string is integer -strict $div] || $div<1 || $div>63} {error "invalid FCLK divider"}
file mkdir $out
open_checkpoint [file join $project life.runs impl_1 system_wrapper_opt.dcp]
set pin [get_pins [get_property SOURCE_PINS [get_clocks clk_fpga_0]]]
if {[llength $pin]!=1} {error "expected one FCLK0 source"}
create_clock -name clk_fpga_0 -period $div $pin
place_design -directive ExtraNetDelay_high
phys_opt_design -directive AggressiveFanoutOpt
route_design -directive AggressiveExplore
phys_opt_design -directive AggressiveExplore
report_timing_summary -file [file join $out ${name}_timing.rpt]
report_utilization -file [file join $out ${name}_utilization.rpt]
set setup [get_timing_paths -delay_type max -max_paths 1]
set hold [get_timing_paths -delay_type min -max_paths 1]
if {![llength $setup] || ![llength $hold] || [get_property SLACK $setup]<0 || [get_property SLACK $hold]<0} {
    error "requested clock failed timing closure"
}
write_checkpoint -force [file join $out routed.dcp]
write_bitstream -force [file join $out ${name}.bit]
set meta [open [file join $out clock.txt] w]
puts $meta $project
puts $meta $div
close $meta
