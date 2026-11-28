"""Validate the pthread workload locally; this does NOT run gem5 or measure FU speed."""
import json
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
(root/'bin').mkdir(exist_ok=True)
command = ['gcc', '-O3', '-pthread', '-fno-tree-vectorize', '-fno-tree-slp-vectorize',
           '-ffp-contract=off', '-fno-unroll-loops', '-Wall', '-Wextra', '-Werror',
           str(root/'workloads/daxpy.c'), '-lm', '-o', str(root/'bin/daxpy_native')]
subprocess.run(command, check=True)
records = []
for p in [1, 2, 4, 8]:
    for n in [1, 257, 8192, 8195]:
        for repeats in [2, 16]:
            for control in [0, 1]:
                run = subprocess.run([str(root/'bin/daxpy_native'), str(p), str(n),
                                      str(repeats), str(control)], text=True,
                                     capture_output=True, timeout=30, check=True)
                if ' PASS' not in run.stdout:
                    raise RuntimeError(run.stdout+run.stderr)
                # Independent Python reference uses the same exact dyadic inputs.
                expected = sum((i % 17)/16 + (0 if control else repeats)*1.25*(i % 29)/16 for i in range(n))
                reported = float(run.stdout.split('checksum=')[1].split()[0])
                if reported != expected:
                    raise RuntimeError('Independent checksum mismatch')
                records.append(dict(threads=p, n=n, repeats=repeats, control=control,
                                    expected_checksum=expected, console=run.stdout.strip()))
output = dict(status='PASS', kind='host-native correctness only; not gem5',
              cases=len(records), compiler_command=command, records=records)
(root/'evidence/native_validation.json').write_text(json.dumps(output, indent=2))
print(f'PASS {len(records)} native pthread cases, including nondivisible and empty partitions.')
print('This validates workload arithmetic and basic threading, not gem5 execution.')
