"""Run Hello World, a smoke suite, or the 24-case fixed-work design sweep."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

from collect import collect_run, summarize

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--gem5', type=Path, required=True)
parser.add_argument('--suite', choices=['hello', 'smoke', 'full'], default='smoke')
parser.add_argument('--n', type=int, default=8192)
parser.add_argument('--repeats', type=int, default=16)
parser.add_argument('--timeout', type=int, default=900)
parser.add_argument('--controls', action='store_true')
parser.add_argument('--resume', action='store_true',
                    help='Revalidate completed matching runs and continue missing cases')
args = parser.parse_args()
gem5 = args.gem5.expanduser().resolve()
if not gem5.is_file():
    parser.error('gem5 executable does not exist: ' + str(gem5))
if args.n < 1 or args.repeats < 1 or args.timeout < 1:
    parser.error('N, repeats and timeout must be positive')
results = ROOT/'results'/args.suite
results.mkdir(parents=True, exist_ok=True)
cases = [(1, 6, 1, False)] if args.suite == 'hello' else (
    [(p, 6, 1, False) for p in [1, 2, 4, 8]] if args.suite == 'smoke' else
    [(p, op, 7-op, False) for op in range(1, 7) for p in [1, 2, 4, 8]])
if args.controls and args.suite != 'hello':
    cases += [(p, 6, 1, True) for p in [1, 2, 4, 8]]
n, repeats = (257, 2) if args.suite == 'smoke' else (args.n, args.repeats)
for threads, op_lat, issue_lat, control in cases:
    name = 'hello' if args.suite == 'hello' else f'op{op_lat}_issue{issue_lat}_p{threads}'+('_empty' if control else '')
    out = results/name
    binary = ROOT/'bin'/('hello_arm' if args.suite == 'hello' else 'daxpy_arm')
    command = [str(gem5), '--outdir='+str(out), str(ROOT/'configs/tlp_minor.py'),
               '--binary', str(binary), '--threads', str(threads),
               '--op-lat', str(op_lat), '--issue-lat', str(issue_lat),
               '--n', str(n), '--repeats', str(repeats)]
    if args.suite == 'hello':
        command.append('--hello')
    if control:
        command.append('--control')
    if out.exists():
        if not args.resume:
            raise SystemExit(f'Refusing to overwrite {out}; use --resume for completed runs or archive failures.')
        try:
            saved_command = json.loads((out/'command.json').read_text())
            saved = json.loads((out/'experiment.json').read_text())
            if saved_command != command or saved.get('status') != 'completed':
                raise ValueError('Saved command differs or the run did not complete')
            if saved.get('guest_sha256') != hashlib.sha256(binary.read_bytes()).hexdigest():
                raise ValueError('Guest binary changed since the saved run')
            if args.suite == 'hello':
                log = (out/'console.log').read_text()
                if 'Hello, World!' not in log or 'code=0' not in log:
                    raise ValueError('Hello World validation is missing')
                print('REUSED PASS '+name, flush=True)
            else:
                metrics = collect_run(out)
                print(f"REUSED PASS {name} roi_ms={metrics['roi_ms']:.6f} checksum={metrics['checksum']:.6f}", flush=True)
        except (ValueError, KeyError, OSError) as error:
            raise SystemExit(f'Cannot resume {out}: {error}. Preserve and inspect the run before retrying.')
        continue
    out.mkdir()
    (out/'command.json').write_text(json.dumps(command, indent=2))
    print('RUN '+name, flush=True)
    start = time.perf_counter()
    try:
        with (out/'console.log').open('w') as log:
            completed = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                       timeout=args.timeout, check=False)
    except subprocess.TimeoutExpired:
        raise SystemExit(f'Timeout in {name}; inspect {out}/console.log')
    (out/'host_runtime.json').write_text(json.dumps({'host_wall_seconds':time.perf_counter()-start}))
    if completed.returncode:
        print((out/'console.log').read_text()[-6000:])
        raise SystemExit(f'gem5 failed in {name}; inspect the complete console.log')
    if args.suite == 'hello':
        text = (out/'console.log').read_text()
        if 'Hello, World!' not in text or 'code=0' not in text:
            raise SystemExit('Hello World output or successful exit is missing')
        print('PASS Hello World in gem5; '+str(out/'console.log'))
    else:
        metrics = collect_run(out)
        print(f"PASS {name} roi_ms={metrics['roi_ms']:.6f} checksum={metrics['checksum']:.6f}", flush=True)
if args.suite != 'hello':
    rows = summarize(results)
    expected = 24 if args.suite == 'full' else 4
    if len(rows) != expected:
        raise SystemExit('Incomplete suite: expected '+str(expected)+' DAXPY cases')
    print(f'COMPLETE {len(rows)} DAXPY cases; summary={results}/summary.csv')
