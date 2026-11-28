# vivado -mode batch -source fpga/build.tcl -tclargs <unused-build-dir> ?FCLK-MHz? ?lanes? ?output-dir? ?fast-scan? ?spread-placement?
set here [file dirname [file normalize [info script]]]
source [file join $here board_clock.tcl]
if {$argc < 1 || $argc > 6} {error "usage: build.tcl <unused-build-dir> ?FCLK-MHz? ?lanes? ?output-dir? ?fast-scan? ?spread-placement?"}
set build [file normalize [lindex $argv 0]]
set mhz [expr {$argc >= 2 ? [lindex $argv 1] : 100}]
set lanes [expr {$argc >= 3 ? [lindex $argv 2] : 24}]
set out [expr {$argc >= 4 ? [file normalize [lindex $argv 3]] : [file join $here output]}]
set fast [expr {$argc >= 5 ? [lindex $argv 4] : 1}]
set spread [expr {$argc >= 6 ? [lindex $argv 5] : 1}]
if {$lanes < 1 || $lanes > 32} {error "lanes must be in 1..32"}
if {$fast ni {0 1}} {error "fast-scan must be 0 or 1"}
if {$spread ni {0 1}} {error "spread-placement must be 0 or 1"}
if {[file exists [file join $build life.xpr]]} {error "choose a fresh build directory"}
create_project life $build -part xc7z020clg484-2
set_param general.maxThreads 8
config_ip_cache -use_cache_location [file join [file dirname $build] life_ip_cache]
add_files -norecurse [list [file join $here life_lane.v] [file join $here life_search.v]]
update_compile_order -fileset sources_1
create_bd_design system
set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7:* processing_system7_0]
# Board clock tree read from Linux debugfs: 33 1/3 MHz PS reference, 1000 MHz
# IO PLL. Linux already initialized the PS and the overlay uses only FCLK0.
set_property -dict [list CONFIG.PCW_USE_M_AXI_GP0 {1} CONFIG.PCW_EN_CLK0_PORT {1} CONFIG.PCW_EN_RST0_PORT {1}] $ps
configure_fclk0 $ps $mhz
make_bd_intf_pins_external [get_bd_intf_pins $ps/DDR]
make_bd_intf_pins_external [get_bd_intf_pins $ps/FIXED_IO]
set_property name DDR [get_bd_intf_ports DDR_0]
set_property name FIXED_IO [get_bd_intf_ports FIXED_IO_0]
set core [create_bd_cell -type module -reference life_search life_search_0]
set_property -dict [list CONFIG.LANES $lanes CONFIG.FAST_SCAN $fast CONFIG.PRIMITIVE 1] $core
set bridge [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_protocol_converter:* gp0_to_lite]
set reset [create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:* rst_fclk0]
connect_bd_intf_net [get_bd_intf_pins $ps/M_AXI_GP0] [get_bd_intf_pins $bridge/S_AXI]
connect_bd_intf_net [get_bd_intf_pins $bridge/M_AXI] [get_bd_intf_pins $core/S_AXI]
connect_bd_net [get_bd_pins $ps/FCLK_CLK0] [get_bd_pins $ps/M_AXI_GP0_ACLK] \
    [get_bd_pins $core/s_axi_aclk] [get_bd_pins $bridge/aclk] [get_bd_pins $reset/slowest_sync_clk]
connect_bd_net [get_bd_pins $ps/FCLK_RESET0_N] [get_bd_pins $reset/ext_reset_in]
connect_bd_net [get_bd_pins $reset/peripheral_aresetn] [get_bd_pins $core/s_axi_aresetn] [get_bd_pins $bridge/aresetn]
assign_bd_address -offset 0x43C00000 -range 4K -target_address_space [get_bd_addr_spaces $ps/Data] \
    [get_bd_addr_segs $core/S_AXI/*]
validate_bd_design
save_bd_design
set bd [get_files system.bd]
generate_target all $bd
add_files -norecurse [make_wrapper -files $bd -top]
set_property top system_wrapper [current_fileset]
update_compile_order -fileset sources_1
if {$spread} {set_property STEPS.PLACE_DESIGN.ARGS.DIRECTIVE AltSpreadLogic_high [get_runs impl_1]}
launch_runs synth_1 -jobs 2
wait_on_run synth_1
if {[get_property PROGRESS [get_runs synth_1]] ne "100%"} {error "synthesis failed"}
launch_runs impl_1 -to_step write_bitstream -jobs 6
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {error "implementation failed"}
open_run impl_1
file mkdir $out
report_timing_summary -file [file join $out timing.rpt]
report_utilization -file [file join $out utilization.rpt]
set worst_setup [get_timing_paths -delay_type max -max_paths 1]
set worst_hold [get_timing_paths -delay_type min -max_paths 1]
if {![llength $worst_setup] || ![llength $worst_hold] ||
    [get_property SLACK $worst_setup] < 0 || [get_property SLACK $worst_hold] < 0} {
    error "timing did not close. See $out/timing.rpt"
}
file copy -force [file join $build life.runs impl_1 system_wrapper.bit] [file join $out life.bit]
file copy -force [file join $build life.gen sources_1 bd system hw_handoff system.hwh] [file join $out life.hwh]
puts "Overlay and timing reports written to $out"
