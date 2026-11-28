# The running AC880 boots with a 33 1/3 MHz crystal and a 1000 MHz IO PLL.
# The PS7 wizard's automatic PLL selection changes with the requested FCLK.
# Lock its model to the measured clock tree; only FCLK divisors are applied by PYNQ.
proc configure_fclk0 {ps mhz} {
    if {$mhz <= 0} {error "FCLK0 must be positive"}
    set div [expr {round(1000.0 / $mhz)}]
    if {$div < 1 || abs(1000.0 / $div - $mhz) > 0.001} {
        error "$mhz MHz is not an exact divider of the board's 1000 MHz IO PLL"
    }
    set d1 [expr {min(63, int(sqrt($div)))}]
    while {$d1 > 1 && $div % $d1} {incr d1 -1}
    set d0 [expr {$div / $d1}]
    if {$d0 > 63} {error "FCLK0 divisor $div is outside the two 6-bit divider fields"}
    set_property CONFIG.PCW_OVERRIDE_BASIC_CLOCK 0 $ps
    set_property -dict [list CONFIG.PCW_CRYSTAL_PERIPHERAL_FREQMHZ {33.333333} \
        CONFIG.PCW_FCLK0_PERIPHERAL_CLKSRC {IO PLL} CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ $mhz] $ps
    set_property CONFIG.PCW_OVERRIDE_BASIC_CLOCK 1 $ps
    set_property -dict [list CONFIG.PCW_IOPLL_CTRL_FBDIV 30 \
        CONFIG.PCW_FCLK0_PERIPHERAL_DIVISOR0 $d0 CONFIG.PCW_FCLK0_PERIPHERAL_DIVISOR1 $d1] $ps
    set actual [get_property CONFIG.PCW_ACT_FPGA0_PERIPHERAL_FREQMHZ $ps]
    set pll [get_property CONFIG.PCW_IO_IO_PLL_FREQMHZ $ps]
    if {abs($actual - $mhz) > 0.001 || abs($pll - 1000.0) > 0.001} {
        error "unexpected PS clock configuration: IO PLL $pll MHz, FCLK0 $actual MHz"
    }
}
