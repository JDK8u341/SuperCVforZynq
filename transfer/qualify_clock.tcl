# Re-time an existing routed FCLK0 design without moving a cell or changing its bitstream.
if {$argc<2} {error "usage: qualify_clock.tcl routed-checkpoint output-directory ?divisor ...?"}
open_checkpoint [file normalize [lindex $argv 0]]
set out [file normalize [lindex $argv 1]]
file mkdir $out
set id [open [file join $out checkpoint.txt] w]
puts $id [file normalize [lindex $argv 0]]
close $id
set pin [get_pins [get_property SOURCE_PINS [get_clocks clk_fpga_0]]]
if {[llength $pin]!=1} {error "could not identify the single PS7 FCLKCLK0 source pin"}
set fp [open [file join $out clocks.tsv] w]
puts $fp "divisor\tperiod_ns\tsetup_ns\thold_ns"
set divisors [expr {$argc>2 ? [lrange $argv 2 end] : {10 9 8 7 6 5}}]
foreach div $divisors {
    if {![string is integer -strict $div] || $div<1 || $div>63} {error "invalid FCLK divider"}
    create_clock -name clk_fpga_0 -period $div $pin
    set sp [get_timing_paths -delay_type max -max_paths 1]
    set hp [get_timing_paths -delay_type min -max_paths 1]
    if {![llength $sp] || ![llength $hp]} {error "missing timing paths"}
    puts $fp "$div\t[get_property PERIOD [get_clocks clk_fpga_0]]\t[get_property SLACK $sp]\t[get_property SLACK $hp]"
    report_timing_summary -file [file join $out div${div}_timing.rpt]
}
report_utilization -file [file join $out utilization.rpt]
close $fp
