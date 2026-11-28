# Assignment 6 counter and resume fix

The observed ARM build reports system.cpu.commitStats0.numInsts, rather than
system.cpu.numInsts. The updated collector supports both names and records its
choice. No workload, binary, FU parameters, or raw results are changed.

From ~/gem5/assignment6_tlp, back up the two original scripts, extract this ZIP
there, then run:

    python3 tools/test_collect.py
    python3 tools/test_run_sweep.py
    python3 tools/run_sweep.py --gem5 ~/gem5/build/ARM/gem5.opt --suite smoke --resume
    python3 tools/show_evidence.py results/smoke

The existing completed one-thread case should print REUSED PASS. The two-, four-,
and eight-thread cases run normally if missing. An incomplete run or binary hash
mismatch still stops safely for inspection. Do not rebuild the guest to apply
this Python-only fix. Save the original error screenshot for troubleshooting and
capture the new completion output after all four cases pass.
