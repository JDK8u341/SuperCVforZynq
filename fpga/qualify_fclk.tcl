# Qualify the routed overlay at a new PS FCLK0 frequency and regenerate its
# Vivado handoff. The fabric clock divider is set by Linux at overlay load.
# vivado -mode batch -source fpga/qualify_fclk.tcl -tclargs <build-dir> <MHz> <fresh-output-dir>
if {$argc != 3} {error "usage: qualify_fclk.tcl <build-dir> <MHz> <fresh-output-dir>"}
lassign $argv build mhz out
source [file join [file dirname [file normalize [info script]]] board_clock.tcl]
set build [file normalize $build]
set out [file normalize $out]
if {$mhz <= 0 || $mhz > 250} {error "invalid FCLK0 frequency"}
if {[file exists [file join $out life.bit]] || [file exists [file join $out life.hwh]]} {
    error "choose an unused output directory"
}
file mkdir $out
set routed [file join $build life.runs impl_1]
open_checkpoint [file join $routed system_wrapper_routed.dcp]
set clk [get_clocks clk_fpga_0]
set source_pin [get_pins [get_property SOURCE_PINS $clk]]
if {[llength $source_pin] != 1} {error "cannot identify the PS7 clock source"}
set period [expr {1000.0 / $mhz}]
create_clock -name clk_fpga_0 -period $period $source_pin
# Same input jitter model as the generated Zynq PS7 constraints.
set_input_jitter [get_clocks clk_fpga_0] [expr {0.03 * $period}]
set report [report_timing_summary -return_string]
set fd [open [file join $out timing.rpt] w]
puts $fd $report
close $fd
if {![string match "*All user specified timing constraints are met.*" $report]} {
    error "routed timing failed at $mhz MHz; see $out/timing.rpt"
}
report_utilization -file [file join $out utilization.rpt]
close_design
open_project [file join $build life.xpr]
set bd [get_files system.bd]
open_bd_design $bd
set ps [get_bd_cells processing_system7_0]
configure_fclk0 $ps $mhz
validate_bd_design
set actual [get_property CONFIG.PCW_ACT_FPGA0_PERIPHERAL_FREQMHZ $ps]
if {abs($actual - $mhz) > 0.001} {error "PS7 obtained $actual MHz, requested $mhz MHz"}
save_bd_design
generate_target all $bd
set hwh [file join $build life.gen sources_1 bd system hw_handoff system.hwh]
set fd [open $hwh r]
set xml [read $fd]
close $fd
# Some derived PS properties are 'NA' on the BD cell. Read their resolved
# values from the handoff which PYNQ will actually use at load time.
foreach {name var} {PCW_IO_IO_PLL_FREQMHZ pll PCW_FCLK0_PERIPHERAL_DIVISOR0 div0 PCW_FCLK0_PERIPHERAL_DIVISOR1 div1} {
    set pattern [format {<PARAMETER NAME="%s" VALUE="([0-9.]+)"} $name]
    if {![regexp $pattern $xml -> $var]} {error "no numeric $name in handoff"}
}
if {abs($pll - 1000) > 0.001 || abs($pll / double($div0 * $div1) - $mhz) > 0.001} {
    error "PS7 handoff ($pll MHz / $div0 / $div1) does not match the running board clock tree"
}
file copy $hwh [file join $out life.hwh]
file copy [file join $routed system_wrapper.bit] [file join $out life.bit]
puts "Routed overlay qualified at $actual MHz; bitstream, handoff and reports in $out"
