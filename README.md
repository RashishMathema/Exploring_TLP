# Assignment 6 Thread Level Parallelism

Target repository: https://github.com/RashishMathema/Exploring_TLP

This package targets the existing ARM gem5 build at ~/gem5/build/ARM/gem5.opt.
It contains an original pthread DAXPY workload, a multicore MinorCPU configuration,
run scripts, checks, and plot generation. **No gem5 runs have been executed in the
preparation workspace.** Host-native correctness tests passed 64 cases. The
statistics parser passed three unit checks. These are not simulator results.

If your instructor requires a particular annotated kernel, preserve its required
annotations when adapting the kernel() function. No instructor snippet was
available when this original implementation was prepared.

## 1. Place the extracted folder in Ubuntu

Extract this ZIP so the project folder is ~/gem5/assignment6_tlp, then:

```bash
cd ~/gem5/assignment6_tlp
mkdir -p evidence
set -o pipefail
```

Why: all scripts resolve paths relative to this project. The evidence directory
preserves logs. pipefail prevents a failed command from appearing successful
merely because tee succeeded.

## 2. Inspect source and compile ARM workloads

Your earlier ARM cross-compiler should already be installed. If missing:

```bash
sudo apt update
sudo apt install gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu
```

```bash
python3 tools/inspect_source.py --gem5-root ~/gem5 | tee evidence/source_inspection.log
bash tools/build.sh ~/gem5
```

Why: record the actual revision and FU classes, confirm ARM ELF binaries, and
preserve disassembly. The main scalar double kernel should contain fmul/fadd,
not vectorized DAXPY or fused fmla. Scalar floating-point operations still use
MinorCPU's FloatSimdFU. Do not mistake lack of packed SIMD for lack of FU use.

The configuration overrides only opLat and issueLat on the one existing
MinorDefaultFloatSimdFU in EACH core's default pool. It retains the other FUs,
forwarding timings, and CPU defaults. No global source edit or gem5 rebuild is
needed for these Python configuration parameters. The collector verifies that
config.ini contains the requested values before accepting each run.

Screenshot 1: source inspection/build log showing revision, pool definitions,
ARM binaries, and successful commands.

## 3. Validate Hello World in gem5

```bash
python3 tools/run_sweep.py --gem5 ~/gem5/build/ARM/gem5.opt --suite hello \
  2>&1 | tee evidence/hello_runs.log
cat results/hello/hello/console.log
```

Why: demonstrate guest execution, not merely running the executable natively.
Screenshot 2 must show gem5's banner/command, Hello, World!, and a successful exit
with code=0. Keep the complete console.log, config.ini, config.json and stats.txt.

## 4. Validate threading before the long sweep

```bash
python3 tools/run_sweep.py --gem5 ~/gem5/build/ARM/gem5.opt --suite smoke \
  2>&1 | tee evidence/smoke_runs.log
python3 tools/show_evidence.py results/smoke
```

Why: test 1/2/4/8 contexts with N=257, which also exercises uneven partitions.
The calling thread is worker zero. Only P-1 pthreads are created for P cores;
there is no hidden coordinator requiring a ninth context at eight workers.
All contexts reference one Process; clone() shares its address space. Do not
create separate Process objects for workers or launch several independent mains.

Screenshot 3: four PASS cases, checksums, and correct thread counts.
If this fails, stop and preserve the failing case's console.log. A native PASS
does not establish that the simulator supports this libc/threading combination.

## 5. Run all six latency pairs and four thread counts

```bash
python3 tools/run_sweep.py --gem5 ~/gem5/build/ARM/gem5.opt --suite full \
  --n 8192 --repeats 16 --controls \
  2>&1 | tee evidence/full_runs.log
```

Why: 24 DAXPY cases cover (opLat,issueLat)=(1,6)...(6,1) and P=1/2/4/8.
The additional four empty controls estimate the cost of the ROI barriers at
(6,1); they are not included among the 24 DAXPY measurements. Do not treat
empty-control time as an exact synchronization-time decomposition for all FUs.
The fixed total problem size gives strong scaling. It is not P times more work.

Each run directory contains its command, full console log, configuration,
experiment metadata, ROI tick boundaries, statistics, per-core CSV, and metrics.
The script stops on failure and refuses to overwrite an existing run directory.
For a retry, archive the failed suite directory under another name first. To
repair a parser after examining real counters, rerun collect.py; completed
simulations do not need to be repeated solely to regenerate tables.

Screenshot 4: final COMPLETE 24 DAXPY cases and representative successful output.

## 6. Generate tables and graphs from the measured data

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python tools/collect.py results/full
python tools/show_evidence.py results/full | tee evidence/summary_table.txt
python tools/plot_results.py results/full
```

Screenshot 5: summary_table.txt, including all latency pairs and thread counts.
Screenshot 6: results/full/latency_sweep.png displayed at a readable size.
Screenshot 7: a representative experiment.json and the actual FloatSimd section
of config.ini, showing the serialized latency values and multicore setup.

## Metrics and interpretation

- ROI: start barrier, repeated DAXPY updates, end barrier. Allocation, warmup,
  pthread_create, pthread_join, and correctness printing are outside the ROI.
- ROI time: (end_tick-start_tick)/tick_frequency, reported in ms.
- Whole-process time: final tick/tick_frequency. Host wall time is separate.
- Same-FU speedup: T(1,op,issue)/T(P,op,issue); efficiency=speedup/P.
- Per-core/thread IPC: retired instructions divided by elapsed ROI clock cycles.
  CPI is its reciprocal. Each core has one context; counts include ROI barriers.
- Aggregate IPC: sum of per-core IPC; it is not a single-core IPC.
- FloatSimd utilization: achieved issue rate divided by ideal issue capacity,
  N_issued*issueLat/ROI_cycles. The collector uses the actual configured opcode
  set and issuedInstType counters, excluding memory and total summaries.
  This issue-capacity metric is NOT the fraction of pipeline stages occupied or
  all cycles the unit is busy. A low value may reflect dependencies or memory.
- No physical power or energy measurements are generated by these scripts.

The supplied configuration has private 32 KiB L1 I/D caches, a shared 512 KiB L2,
64-byte lines, and a 512 MiB DDR3 address range at a fixed 1 GHz clock. It uses
gem5's classic coherent timing hierarchy and the ARM ISA, not an explicit Ruby
protocol sweep. Coherence and memory consistency are different concepts. SE mode
does not simulate a full OS scheduler. Different thread counts also change total
private cache capacity, so speedup cannot be attributed solely to FU latency.

## What to discuss after the runs

Identify the lowest measured ROI time for each thread count. Compare six FU
designs at a fixed thread count separately from parallel speedup at a fixed FU.
Do not predict the winner from opLat+issueLat alone: lower opLat benefits dependent
operations; lower issueLat benefits sustained independent issue. The sum of the
parameters is NOT the completion time of every instruction. Memory, barriers,
issue width, forwarding, caches, and work size may dominate either effect.

## Troubleshooting evidence

- Missing file/directory: check pwd and extract under the path used above.
- ELF/ISA mismatch: run file bin/daxpy_arm and use build/ARM/gem5.opt.
- pthread_create/no spare context: verify P cores, one context/core, P-1 creates.
- Unsupported syscall or futex/clone failure: retain the full log and record
  gem5 revision/libc/compiler. Do not ignore the failure or count it as a pass.
  A compatible libc/m5threads port or full-system setup may be needed.
- Deadlock/tick limit: first run the smoke suite; inspect both ROI markers and
  barrier participant counts. Do not replace barriers with unsynchronized flags.
- Missing FU counters: inspect issuedInstType in stats.txt and the local source.
  Do not substitute committed instruction counts or a made-up busy percentage.
- Existing output directory: archive it before restarting; keep failing logs.
- DRAM capacity/assigned-range warning: record it; the requested accessible range
  is 512 MiB. A warning alone is not proof of correct or failed computation.

Capture an error screenshot only if that error actually occurs. Pair it with the
exact correction and successful rerun. There are no invented error screenshots.

## GitHub and submission

Upload the project source/configuration/scripts, README, selected measured
summaries/plots, and screenshots to:
https://github.com/RashishMathema/Exploring_TLP

The supplied .gitignore excludes results/ and binaries. Explicitly add selected
small results/evidence files after reviewing them; do not add every simulator
artifact blindly. The package has not been pushed from this workspace.

Submit Part 1's completed literature review separately. Part 2's document is an
experiment guide until the real gem5 sweep and screenshots are incorporated.
Return summary.csv, all per_core.csv files, representative console.log/config.ini,
and screenshots to finalize the findings without inventing any simulator output.
