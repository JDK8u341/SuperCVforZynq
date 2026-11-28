# vivado -mode batch -source long_symmetric/build.tcl -tclargs BUILD OUTPUT
if {$argc != 2} {error "expected BUILD OUTPUT"}
set symdir [file dirname [file normalize [info script]]]
set build [file normalize [lindex $argv 0]]
set artifact [file normalize [lindex $argv 1]]
set generated [file join $build generated_orbit_rtl]
if {[info exists env(LIFE_PYTHON)]} {set py $env(LIFE_PYTHON)} else {set py python}
if {[info exists ::orbit_d4]} {set generator [file join $symdir d4 generate.py]} else {set generator [file join $symdir generate.py]}
exec $py -I $generator $generated
set fp [open [file join $symdir .. long_search build.tcl] r]
set common [read $fp]
close $fp
set argv [list $build $artifact 100 32]
set argc 4
set original {set here [file dirname [file normalize [info script]]]}
set clockline {source [file join $here .. fpga board_clock.tcl]}
if {[string first $original $common]<0 || [string first $clockline $common]<0} {
    error "long_search build template changed"
}
eval [string map [list $original [list set here $generated] $clockline \
        [list source [file normalize [file join $symdir .. fpga board_clock.tcl]]]] $common]
