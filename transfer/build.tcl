if {$argc ni {2 3 4}} {error "usage: build.tcl build-dir output-dir ?layered|seam|marginal|frontier|frontier8|orbit4|witness_index|witness_filter|witness_dma|orbit_pipe|orbit_split|orbit_ternary|orbit_ternary4|orbit_cubes|orbit_cubes_dma|orbit_resident|orbit_resident_mmcm|generated-signature-directory? ?MHz?"}
set mmcm [expr {$argc>=3 && [lindex $argv 2] eq "orbit_resident_mmcm"}]
set resident [expr {$argc>=3 && [lindex $argv 2] in {orbit_resident orbit_resident_mmcm}}]
set cube_dma [expr {$resident || ($argc>=3 && [lindex $argv 2] eq "orbit_cubes_dma")}]
set cubes [expr {$cube_dma || ($argc>=3 && [lindex $argv 2] eq "orbit_cubes")}]
set ternary4 [expr {$argc>=3 && [lindex $argv 2] eq "orbit_ternary4"}]
set ternary [expr {$argc>=3 && [lindex $argv 2] in {"orbit_ternary" "orbit_ternary4"}}]
set orbit_split [expr {$argc>=3 && [lindex $argv 2] in {"orbit_split" "orbit_ternary" "orbit_ternary4"}}]
set orbit_pipe [expr {$argc>=3 && [lindex $argv 2] in {"orbit_pipe" "orbit_split" "orbit_ternary" "orbit_ternary4"}}]
set index_dma [expr {$argc>=3 && [lindex $argv 2] eq "witness_dma"}]
set index [expr {$argc>=3 && [lindex $argv 2] in {"witness_index" "witness_filter" "witness_dma"}}]
set index_filter [expr {$argc>=3 && [lindex $argv 2] in {"witness_filter" "witness_dma"}}]
set frontier [expr {$argc>=3 && [lindex $argv 2] in {"frontier" "frontier8" "orbit4"}}]
set small [expr {$argc>=3 && [lindex $argv 2] eq "orbit4"}]
set farm [expr {$argc>=3 && [lindex $argv 2] eq "frontier8"}]
set marginal [expr {$argc>=3 && [lindex $argv 2] eq "marginal"}]
set seam [expr {$argc>=3 && [lindex $argv 2] eq "seam"}]
set layered [expr {$argc>=3 && [lindex $argv 2] in {"layered" "seam"}}]
set signature [expr {$argc>=3 && !$layered && !$marginal && !$frontier && !$index && !$orbit_pipe && !$cubes}]
set here [file dirname [file normalize [info script]]]
source [file join [file dirname $here] fpga board_clock.tcl]
set build [file normalize [lindex $argv 0]]
set out [file normalize [lindex $argv 1]]
set mhz [expr {$argc==4 ? [lindex $argv 3] : 100}]
if {[file exists [file join $build life.xpr]]} {error "choose a fresh project directory"}
create_project life $build -part xc7z020clg484-2
set_param general.maxThreads 8
config_ip_cache -use_cache_location [file join [file dirname $build] life_ip_cache]
add_files -norecurse [list [file join $here core.v] [file join $here transfer_search.v]]
if {$cube_dma} {add_files -norecurse [file join $here orbit_cube_dma.v]}
if {$cubes} {add_files -norecurse [file join $here orbit_cubes.v]}
if {$orbit_pipe || $resident} {add_files -norecurse [file join $here orbit_pipe.v]}
if {$orbit_split || $resident} {add_files -norecurse [file join $here orbit_split.v]}
if {$ternary} {add_files -norecurse [file join $here orbit_ternary.v]}
if {$marginal} {add_files -norecurse [file join $here marginal_core.v]}
if {$frontier} {add_files -norecurse [file join $here frontier_core.v]}
if {$farm} {add_files -norecurse [file join $here frontier_farm.v]}
if {$small || $index} {add_files -norecurse [file join $here small_orbit.v]}
if {$index} {add_files -norecurse [file join $here witness_index.v]}
if {$index_dma} {add_files -norecurse [file join $here witness_dma.v]}
if {$signature} {
    set sig [file normalize [lindex $argv 2]]
    add_files -norecurse [list [file join $here signature_core.v] [file join $sig signature_rom.v] [file join $sig signature_ranges.vh]]
    set_property is_global_include true [get_files signature_ranges.vh]
    set_property include_dirs [list $sig] [current_fileset]
}
update_compile_order -fileset sources_1
create_bd_design system
set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7:* processing_system7_0]
# Board clock tree read from Linux debugfs: 33 1/3 MHz PS reference, 1000 MHz
# IO PLL. Linux already initialized the PS and the overlay uses only FCLK0.
set_property -dict [list CONFIG.PCW_USE_S_AXI_HP0 {1} CONFIG.PCW_S_AXI_HP0_DATA_WIDTH {64} CONFIG.PCW_USE_M_AXI_GP0 {1} CONFIG.PCW_EN_CLK0_PORT {1} CONFIG.PCW_EN_RST0_PORT {1}] $ps
configure_fclk0 $ps [expr {$mmcm ? 50 : $mhz}]
make_bd_intf_pins_external [get_bd_intf_pins $ps/DDR]
make_bd_intf_pins_external [get_bd_intf_pins $ps/FIXED_IO]
set_property name DDR [get_bd_intf_ports DDR_0]
set_property name FIXED_IO [get_bd_intf_ports FIXED_IO_0]
set core [create_bd_cell -type module -reference transfer_search transfer_search_0]
if {$cubes} {set_property CONFIG.ORBIT_CUBES [expr {$resident ? 3 : $cube_dma ? 2 : 1}] $core}
if {$orbit_pipe} {set_property CONFIG.ORBIT_PIPE 1 $core}
if {$orbit_split} {set_property CONFIG.ORBIT_SPLIT [expr {$ternary4 ? 3 : $ternary ? 2 : 1}] $core}
if {$signature} {set_property CONFIG.SIGNATURE 1 $core}
if {$layered} {set_property CONFIG.LAYERED 1 $core}
if {$seam} {set_property CONFIG.SEAM 1 $core}
if {$marginal} {set_property CONFIG.MARGINAL 1 $core}
if {$frontier} {set_property CONFIG.FRONTIER 1 $core}
if {$farm} {set_property CONFIG.FARM 1 $core}
if {$small} {set_property CONFIG.SMALL_ORBIT 1 $core}
if {$index} {set_property CONFIG.WITNESS_INDEX 1 $core}
if {$index_filter} {set_property CONFIG.INDEX_FILTER 1 $core}
if {$index_dma} {set_property CONFIG.INDEX_DMA 1 $core}
if {$mhz>100} {set_property CONFIG.FAST 1 $core}
if {$mhz>143} {set_property CONFIG.INPUT_REG [expr {$resident && !$mmcm ? 2 : 1}] $core}

set bridge [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_protocol_converter:* gp0_to_lite]
set reset [create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:* rst_fclk0]
connect_bd_intf_net [get_bd_intf_pins $ps/M_AXI_GP0] [get_bd_intf_pins $bridge/S_AXI]
connect_bd_intf_net [get_bd_intf_pins $bridge/M_AXI] [get_bd_intf_pins $core/S_AXI]
set fabric_clock [get_bd_pins $ps/FCLK_CLK0]
if {$mmcm} {
    set synthclk [create_bd_cell -type ip -vlnv xilinx.com:ip:clk_wiz:* search_clock]
    set_property -dict [list CONFIG.PRIM_SOURCE No_buffer CONFIG.PRIMITIVE MMCM \
        CONFIG.PRIM_IN_FREQ 50 CONFIG.CLKOUT1_REQUESTED_OUT_FREQ $mhz \
        CONFIG.USE_RESET false CONFIG.USE_LOCKED true] $synthclk
    connect_bd_net $fabric_clock [get_bd_pins $synthclk/clk_in1]
    connect_bd_net [get_bd_pins $synthclk/locked] [get_bd_pins $reset/dcm_locked]
    set fabric_clock [get_bd_pins $synthclk/clk_out1]
}
connect_bd_net $fabric_clock [get_bd_pins $ps/M_AXI_GP0_ACLK] \
    [get_bd_pins $core/s_axi_aclk] [get_bd_pins $bridge/aclk] [get_bd_pins $reset/slowest_sync_clk]
connect_bd_net [get_bd_pins $ps/FCLK_RESET0_N] [get_bd_pins $reset/ext_reset_in]
connect_bd_net [get_bd_pins $reset/peripheral_aresetn] [get_bd_pins $core/s_axi_aresetn] [get_bd_pins $bridge/aresetn]
set hp [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_protocol_converter:* hp_read]
connect_bd_intf_net [get_bd_intf_pins $core/M_AXI] [get_bd_intf_pins $hp/S_AXI]
connect_bd_intf_net [get_bd_intf_pins $hp/M_AXI] [get_bd_intf_pins $ps/S_AXI_HP0]
connect_bd_net $fabric_clock [get_bd_pins $hp/aclk] [get_bd_pins $ps/S_AXI_HP0_ACLK]
connect_bd_net [get_bd_pins $reset/peripheral_aresetn] [get_bd_pins $hp/aresetn]
assign_bd_address -target_address_space [get_bd_addr_spaces $core/M_AXI] [get_bd_addr_segs $ps/S_AXI_HP0/HP0_DDR_LOWOCM]
assign_bd_address -offset 0x43C00000 -range 4K -target_address_space [get_bd_addr_spaces $ps/Data] \
    [get_bd_addr_segs $core/S_AXI/*]
validate_bd_design
save_bd_design
set bd [get_files system.bd]
generate_target all $bd
add_files -norecurse [make_wrapper -files $bd -top]
set_property top system_wrapper [current_fileset]
update_compile_order -fileset sources_1
set_property STEPS.PLACE_DESIGN.ARGS.DIRECTIVE AltSpreadLogic_high [get_runs impl_1]
launch_runs synth_1 -jobs 2
wait_on_run synth_1
if {[get_property PROGRESS [get_runs synth_1]] ne "100%"} {error "synthesis failed"}
launch_runs impl_1 -to_step write_bitstream -jobs 6
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {error "implementation failed"}
open_run impl_1
file mkdir $out
set name [expr {$resident ? "orbit_resident" : $cube_dma ? "orbit_cubes_dma" : $cubes ? "orbit_cubes" : $ternary4 ? "orbit_ternary4" : $ternary ? "orbit_ternary" : $orbit_split ? "orbit_split" : $orbit_pipe ? "orbit_pipe" : $index_dma ? "witness_dma" : $index_filter ? "witness_filter" : $index ? "witness_index" : $small ? "orbit4" : $farm ? "frontier8" : $frontier ? "frontier" : $signature ? "signature" : $marginal ? "marginal" : $seam ? "seam" : $layered ? "layered" : "transfer"}]
set prefix [expr {$argc>=3 ? "${name}_" : ""}]
if {$mmcm} {set name orbit_resident_mmcm;set prefix "${name}_"}
set frontier_rerouted 0
if {$frontier && [get_property SLACK [get_timing_paths -delay_type max -max_paths 1]]<0} {
    phys_opt_design -directive AggressiveExplore
    set frontier_rerouted 1
}
report_timing_summary -file [file join $out ${prefix}timing.rpt]
report_utilization -file [file join $out ${prefix}utilization.rpt]
set worst_setup [get_timing_paths -delay_type max -max_paths 1]
set worst_hold [get_timing_paths -delay_type min -max_paths 1]
if {![llength $worst_setup] || ![llength $worst_hold] ||
    [get_property SLACK $worst_setup] < 0 || [get_property SLACK $worst_hold] < 0} {
    error "timing did not close. See $out/${prefix}timing.rpt"
}
if {$frontier_rerouted} {
    write_bitstream -force [file join $out $name.bit]
} else {
    file copy -force [file join $build life.runs impl_1 system_wrapper.bit] [file join $out $name.bit]
}
file copy -force [file join $build life.gen sources_1 bd system hw_handoff system.hwh] [file join $out $name.hwh]
puts "Overlay and timing reports written to $out"
