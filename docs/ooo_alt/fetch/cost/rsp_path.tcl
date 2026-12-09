# Worst path from the I-cache response / fetch_if.ready inputs (the early-unlock source)
# into any register, TT corner, 800 MHz SDC of the mapped netlist.
read_liberty $::env(LIB_TGT)
set_cmd_units -time ns -capacitance fF -voltage V -current mA -resistance kOhm -power mW -distance um
read_verilog $::env(NETLIST)
link_design $::env(TOP)
read_sdc $::env(SDC_FILE)
foreach p {ic_rsp_valid ic_rsp_data* ic_rsp_tag* f_ready} {
  set paths [find_timing_paths -from [get_ports $p] -path_delay max -group_path_count 1]
  foreach path $paths {
    puts [format "FROM %-14s slack %.4f ns  to %s" $p [get_property $path slack] \
      [get_full_name [get_property $path endpoint]]]
  }
}
exit
