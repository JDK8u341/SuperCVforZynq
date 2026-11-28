# Verify setup/hold on the routed checkpoint before changing the HWH clock divisor.
# vivado -mode batch -source long_symmetric/qualify.tcl -tclargs BUILD MHz NEW_OUTPUT
set basedir [file dirname [file normalize [info script]]]
set profile [open [file join $basedir .. fpga qualify_fclk.tcl] r]
set code [read $profile]
close $profile
set old {source [file join [file dirname [file normalize [info script]]] board_clock.tcl]}
set clockpath [file normalize [file join $basedir .. fpga board_clock.tcl]]
if {[string first $old $code] < 0} {error "unrecognized base clock qualification script"}
eval [string map [list $old [list source $clockpath] life.runs longlife.runs life.gen longlife.gen \
        life.xpr longlife.xpr life.bit long.bit life.hwh long.hwh] $code]
