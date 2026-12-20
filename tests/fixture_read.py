#!/usr/bin/env python3
"""fixture_read.py ROOT COMPONENT REPORT — stand in for a critic's full read in tests/run_fixture.sh.

Writes the read receipt hooks/read-gate.py would record for a full, in-order read of what
`record-score COMPONENT` requires, and a reading record in REPORT (plan 2026-12-18, item E).
"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_pipeline import simulate_full_read
root, comp, report = pathlib.Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3]
simulate_full_read(root, ("state", "record-score", comp, "0", "--report", report))
print(f"simulated full read for {comp}")
