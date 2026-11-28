# Assignment 6 MinorCPU suspension workaround

This update keeps the counter/resume correction and changes the workload's
blocking barriers to correctly ordered one-shot C11 atomic spin barriers. It
uses pthread_tryjoin_np polling outside the measured region. It does not remove
gem5 assertions or change FloatSimdFU latency semantics.

Likely trigger: a blocking pthread barrier suspends a context through a futex
wait, conflicting with the observed MinorCPU commit path. The supplied panic
proves a suspended-context commit, but no syscall trace was available to prove
the exact triggering call. Treat this as a compatibility workaround to validate.

1. Preserve the complete error log and screenshot.
2. From ~/gem5/assignment6_tlp, archive workloads/daxpy.c and configs/tlp_minor.py.
3. Extract this ZIP there. It contains source and tools, no result directories.
4. Move results/smoke to an archive name outside that suite. All four smoke cases
   must use the same new binary; do not combine the old one-thread measurement.
5. bash tools/build.sh ~/gem5
6. python3 tools/run_sweep.py --gem5 ~/gem5/build/ARM/gem5.opt --suite smoke
7. Only after all four pass, show_evidence.py results/smoke and run the full sweep.

No gem5 simulator rebuild is required. If an old full sweep exists, archive it
before beginning a new one with this binary. A previous simulation cannot be
resumed across a changed guest hash. The 64 native arithmetic cases pass with
this workload, but this does not establish target simulator compatibility.

The guest prints SYNC mode=atomic_spin barriers=one_shot join=tryjoin_poll.
Document active waiting in the final report. IPC includes spin instructions,
which do not count as useful DAXPY arithmetic. Spin waiting also creates traffic;
it is not an energy-efficiency claim. Core counts and all six latency pairs
remain unchanged. Capture actual successful runs before reporting results.
