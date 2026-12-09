set target_period 0.45977011494252873
set target_uncertainty 0.009195402298850575
set target_io_delay 0.022988505747126436
set input_transition_ns 0.08
set output_load_ff 20.0
create_clock -name clk -period $target_period [get_ports clk]
set_clock_uncertainty $target_uncertainty [get_clocks clk]
create_clock -name ext_clk -period $target_period
set data_inputs {}
foreach p [all_inputs] {
    if {$p ne "clk" && $p ne "reset"} { lappend data_inputs $p }
}
set_input_delay $target_io_delay -clock ext_clk $data_inputs
set_input_transition $input_transition_ns $data_inputs
set_output_delay $target_io_delay -clock ext_clk [all_outputs]
set_load $output_load_ff [all_outputs]
set_ideal_network [get_ports reset]
set_false_path -from [get_ports reset]

