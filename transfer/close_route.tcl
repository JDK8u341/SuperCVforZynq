# Optimize the already-routed index at its original FCLK0 target. Emit a new
# image only if both setup and hold close after physical optimization.
if {$argc ni {2 3}} {error "usage: close_route.tcl project-directory output-directory ?witness_dma|orbit_pipe|orbit_split|orbit_ternary|orbit_ternary4|orbit_cubes|orbit_cubes_dma|orbit_resident|orbit_resident_mmcm?"}
set name [expr {$argc==3 ? [lindex $argv 2] : "witness_dma"}]
if {$name ni {witness_dma orbit_pipe orbit_split orbit_ternary orbit_ternary4 orbit_cubes orbit_cubes_dma orbit_resident orbit_resident_mmcm}} {error "unsupported image"}
set project [file normalize [lindex $argv 0]]
set out [file normalize [lindex $argv 1]]
file mkdir $out
open_checkpoint [file join $project life.runs impl_1 system_wrapper_routed.dcp]
set div [get_property PERIOD [get_clocks clk_fpga_0]]
set integer_div [expr {round($div)}]
if {$div!=$integer_div} {error "FCLK0 is not an integer IO PLL divider"}
foreach directive {AggressiveExplore ExploreWithAggressiveHoldFix} {
    phys_opt_design -directive $directive
    if {[get_property SLACK [get_timing_paths -delay_type max -max_paths 1]]>=0 &&
        [get_property SLACK [get_timing_paths -delay_type min -max_paths 1]]>=0} {break}
}
report_timing_summary -file [file join $out ${name}_timing.rpt]
report_utilization -file [file join $out ${name}_utilization.rpt]
foreach type {min max} {
    set path [get_timing_paths -delay_type $type -max_paths 1]
    if {![llength $path] || [get_property SLACK $path]<0} {error "post-route timing failed"}
}
write_checkpoint -force [file join $out routed.dcp]
write_bitstream -force [file join $out ${name}.bit]
if {$name eq "orbit_resident_mmcm"} {
    # The clock manager's feedback and output factors are part of this bitstream.
    file copy -force [file join $project life.gen sources_1 bd system hw_handoff system.hwh] [file join $out ${name}.hwh]
}
set meta [open [file join $out clock.txt] w]
puts $meta $project
puts $meta $integer_div
close $meta
