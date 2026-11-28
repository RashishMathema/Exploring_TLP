"""Print a readable evidence table from measured results only."""
import argparse
import configparser
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('results', type=Path)
args = parser.parse_args()
rows = json.loads((args.results/'summary.json').read_text())
print('MEASURED GEM5 DAXPY RESULTS | same-FU one-thread speedup baseline')
print('opLat issueLat threads    ROI ms    speedup efficiency   FU issue-util')
for r in sorted(rows, key=lambda x:(x['op_lat'], x['threads'])):
    speedup = r['speedup_same_fu']
    efficiency = r['parallel_efficiency']
    if speedup is None or efficiency is None:
        raise SystemExit('A matching one-thread baseline is missing')
    print(f"{r['op_lat']:5d} {r['issue_lat']:8d} {r['threads']:7d} {r['roi_ms']:9.6f} {speedup:10.4f} {efficiency:10.4f} {r['mean_issue_capacity_utilization']:14.5f}")
print('FU issue-util = issued FloatSimd operations * issueLat / elapsed ROI cycles; not pipeline occupancy.')
print('Correctness:', ', '.join(sorted({r['output'] for r in rows})))
