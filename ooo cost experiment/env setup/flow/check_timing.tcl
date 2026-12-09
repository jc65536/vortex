set RPT_DIR $::env(RPT_DIR)
read_liberty $::env(LIB_TGT)
set_cmd_units -time ns -capacitance fF -voltage V -current mA -resistance kOhm -power mW -distance um
read_verilog $::env(NETLIST)
link_design $::env(TOP)
read_sdc $::env(SDC_FILE)
check_setup -verbose > [file join $RPT_DIR "check_setup.rpt"]
report_checks -path_delay max -group_path_count 10 -digits 4 \
    -format full_clock_expanded -fields {slew cap input_pin fanout} \
    > [file join $RPT_DIR "setup_top10.rpt"]
report_checks -path_delay max -from [all_registers -output_pins] \
    -to [all_registers -data_pins] -group_path_count 5 -digits 4 \
    -format full_clock_expanded \
    > [file join $RPT_DIR "register_paths.rpt"]
exit
