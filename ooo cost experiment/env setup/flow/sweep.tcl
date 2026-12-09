read_liberty $::env(LIB_TGT)
set_cmd_units -time ns -capacitance fF -voltage V -current mA -resistance kOhm -power mW -distance um
read_verilog $::env(NETLIST)
link_design $::env(TOP)
set root $::env(ROOT)
set out $::env(RPT_DIR)
file mkdir $out
set result [open [file join $out points.csv] w]
puts $result "profile,frequency_mhz,period_ns,setup_slack_ns,hold_slack_ns,setup_hold_pass,electrical_violations,input_transition_ns,output_load_ff"
set boundaries [open [file join $out boundaries.csv] w]
puts $boundaries "profile,highest_passing_mhz,next_failing_mhz,pass_setup_slack_ns,fail_setup_slack_ns,pass_hold_slack_ns,pass_electrical_violations"
array set measured {}

proc measure {profile mhz transition load} {
    global root out result measured
    set key "${profile}_${mhz}"
    if {[info exists measured($key)]} { return $measured($key) }
    set dir [file join $out $key]
    file mkdir $dir
    delete_clock -all
    set target_period [expr {1000.0 / $mhz}]
    set target_uncertainty [expr {$target_period * 0.02}]
    if {[info exists ::env(UNCERTAINTY_NS)]} { set target_uncertainty $::env(UNCERTAINTY_NS) }
    set target_io_delay [expr {$target_period * 0.05}]
    set input_transition_ns $transition
    set output_load_ff $load
    set sdc_dir [file join $::env(SDC_DIR) $key]
    file mkdir $sdc_dir
    set sdc_path [file join $sdc_dir constraints.sdc]
    set sdc [open $sdc_path w]
    foreach name {target_period target_uncertainty target_io_delay input_transition_ns output_load_ff} {
        puts $sdc "set $name [set $name]"
    }
    set source [open [file join $root {env setup} sdc sweep.sdc] r]
    puts $sdc [read $source]
    close $source
    close $sdc
    read_sdc $sdc_path
    report_worst_slack -max -digits 9 > [file join $dir setup_slack.rpt]
    report_worst_slack -min -digits 9 > [file join $dir hold_slack.rpt]
    report_tns -digits 6 > [file join $dir tns.rpt]
    foreach {kind variable} {setup setup_slack hold hold_slack} {
        set file [open [file join $dir ${kind}_slack.rpt] r]
        set text [read $file]
        close $file
        if {![regexp {worst slack (?:max|min)\s+([-+0-9.eE]+)} $text unused value]} {
            error "Missing $kind slack at $profile / $mhz MHz"
        }
        set $variable $value
    }
    check_setup -verbose > [file join $dir check_setup.rpt]
    set file [open [file join $dir check_setup.rpt] r]
    set check [string trim [read $file]]
    close $file
    if {$check ne ""} { error "Constraint coverage warning: $dir : $check" }
    report_checks -path_delay max -group_path_count 1 -digits 6 \
        -format full_clock_expanded > [file join $dir setup_path.rpt]
    report_checks -path_delay min -group_path_count 1 -digits 6 \
        -format full_clock_expanded > [file join $dir hold_path.rpt]
    report_check_types -max_slew -max_capacitance -min_pulse_width -min_period \
        -violators -digits 6 > [file join $dir electrical.rpt]
    set file [open [file join $dir electrical.rpt] r]
    set electrical [read $file]
    close $file
    set violations [regexp -all {VIOLATED} $electrical]
    set pass [expr {$setup_slack >= 0 && $hold_slack >= 0}]
    set measured($key) [list $setup_slack $hold_slack $pass $violations]
    puts $result "$profile,$mhz,$target_period,$setup_slack,$hold_slack,$pass,$violations,$transition,$load"
    flush $result
    return $measured($key)
}

set profiles {{nominal 0.02 5.0} {light 0.005 1.0} {heavy 0.08 20.0}}
if {[info exists ::env(PROFILES)]} { set profiles $::env(PROFILES) }
set grid {400 600 800 1000 1200 1400 1500 1600 1800 2000 2500 3000 4000 5000 10000}
if {[info exists ::env(TEST_FREQUENCIES)]} {
    foreach profile_config $profiles {
        lassign $profile_config profile transition load
        foreach mhz $::env(TEST_FREQUENCIES) { measure $profile $mhz $transition $load }
    }
    close $result
    close $boundaries
    exit
}
foreach profile_config $profiles {
    lassign $profile_config profile transition load
    set highest 0
    foreach mhz $grid {
        set point [measure $profile $mhz $transition $load]
        if {[lindex $point 2]} { set highest $mhz }
    }
    if {$highest == 0} { error "No setup/hold passing point found: $profile" }
    set failing 0
    foreach mhz $grid {
        if {$mhz > $highest} { set failing $mhz; break }
    }
    if {$failing == 0} { error "Upper bound not reached: increase frequency grid" }
    while {$failing - $highest > 1} {
        set middle [expr {($highest + $failing) / 2}]
        set point [measure $profile $middle $transition $load]
        if {[lindex $point 2]} { set highest $middle } else { set failing $middle }
    }
    set pass_point [measure $profile $highest $transition $load]
    set fail_point [measure $profile $failing $transition $load]
    puts $boundaries "$profile,$highest,$failing,[lindex $pass_point 0],[lindex $fail_point 0],[lindex $pass_point 1],[lindex $pass_point 3]"
    flush $boundaries
    puts "BOUNDARY $::env(VARIANT) $::env(CORNER) $profile $highest / $failing MHz"
}
close $result
close $boundaries
exit
