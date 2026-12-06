#!/usr/bin/env python3
import csv
import re
import sys
from pathlib import Path

log = Path(sys.argv[1]).read_text(errors="replace")
if re.search(r"^Error", log, re.M):
    raise RuntimeError("STA error: " + sys.argv[1])
warnings = re.findall(r"^Warning.*$", log, re.M)
if any("Warning 1212:" not in w or "timing group from output port" not in w for w in warnings):
    raise RuntimeError("Unreviewed STA warning: " + sys.argv[1])
path = Path(sys.argv[2])
with (path / "points.csv").open() as f:
    points = list(csv.DictReader(f))
assert points
for p in points:
    directory = path / f"{p['profile']}_{p['frequency_mhz']}"
    assert not (directory / "check_setup.rpt").read_text().strip()
if len(sys.argv) > 3:
    with (path / "boundaries.csv").open() as f:
        assert len(list(csv.DictReader(f))) == int(sys.argv[3])
