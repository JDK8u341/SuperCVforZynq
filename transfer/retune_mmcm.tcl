# Change only the output divider of the routed resident MMCM. All MMCM input,
# feedback and VCO settings stay at their original characterized values.
if {$argc!=3} {error "usage: retune_mmcm.tcl project-directory output-directory CLKOUT0_DIVIDE_F"}
set project [file normalize [lindex $argv 0]]
set out [file normalize [lindex $argv 1]]
set output_div [lindex $argv 2]
if {![string is double -strict $output_div] || $output_div<2 || $output_div>128 ||
    $output_div*8!=round($output_div*8)} {error "expected an MMCM fractional output divider in steps of 1/8"}
file mkdir $out
open_checkpoint [file join $project life.runs impl_1 system_wrapper_routed.dcp]
set c [get_cells -hier -filter {REF_NAME == MMCME2_ADV}]
if {[llength $c]!=1} {error "expected one resident clock manager"}
set old_div [get_property CLKOUT0_DIVIDE_F $c]
set clock_pin [get_pins -of_objects $c -filter {REF_PIN_NAME == CLKOUT0}]
set old_clock [get_clocks -of_objects $clock_pin]
set old_period [get_property PERIOD $old_clock]
if {[llength $old_clock]!=1 || $old_period<=0} {error "cannot identify search clock"}
set_property CLKOUT0_DIVIDE_F $output_div $c
update_timing
set clock [get_clocks -of_objects $clock_pin]
set period [get_property PERIOD $clock]
if {abs($period-$old_period*$output_div/$old_div)>0.002} {error "generated timing clock did not follow the new MMCM setting"}
report_timing_summary -file [file join $out orbit_resident_mmcm_timing.rpt]
report_utilization -file [file join $out orbit_resident_mmcm_utilization.rpt]
foreach type {max min} {
    set path [get_timing_paths -delay_type $type -max_paths 1]
    if {![llength $path] || [get_property SLACK $path]<0} {error "timing closure failed for divider $output_div"}
}
write_bitstream -force [file join $out orbit_resident_mmcm.bit]
set meta [open [file join $out mmcm.txt] w]
puts $meta $project
puts $meta $old_div
puts $meta $output_div
close $meta
