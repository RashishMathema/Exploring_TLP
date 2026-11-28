"""Plot completed, measured sweep data. No illustrative numbers are supplied."""
import argparse
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

parser = argparse.ArgumentParser()
parser.add_argument('results', type=Path)
args = parser.parse_args()
rows = json.loads((args.results/'summary.json').read_text())
if len(rows) != 24:
    raise SystemExit('A complete 24-case sweep is required before final plotting')
fig, axes = plt.subplots(1, 3, figsize=(14, 4), layout='constrained')
for p in [1, 2, 4, 8]:
    selected = sorted([r for r in rows if r['threads'] == p], key=lambda r:r['op_lat'])
    if [r['op_lat'] for r in selected] != list(range(1, 7)):
        raise SystemExit('Missing or duplicate latency pairs')
    x = [r['op_lat'] for r in selected]
    axes[0].plot(x, [r['roi_ms'] for r in selected], 'o-', label=f'{p} threads')
    axes[1].plot(x, [r['speedup_same_fu'] for r in selected], 'o-', label=f'{p} threads')
    axes[2].plot(x, [r['mean_issue_capacity_utilization'] for r in selected], 'o-', label=f'{p} threads')
for ax in axes:
    ax.set_xlabel('opLat (issueLat = 7 - opLat)'); ax.set_xticks(range(1, 7)); ax.grid(alpha=.25)
axes[0].set_ylabel('Measured ROI time (ms)')
axes[1].set_ylabel('Speedup over one thread with the same FU')
axes[2].set_ylabel('Mean FloatSimd issue-capacity utilization')
axes[0].legend()
fig.suptitle('Measured multicore MinorCPU DAXPY design sweep')
fig.savefig(args.results/'latency_sweep.png', dpi=180)
print(args.results/'latency_sweep.png')
