"""Parse the first (ROI) statistics block; never substitute fabricated metrics."""
import csv
import configparser
import json
import math
from pathlib import Path
import re


def first_stats_block(path):
    text = Path(path).read_text()
    begin = text.find('---------- Begin Simulation Statistics ----------')
    end = text.find('---------- End Simulation Statistics   ----------', begin)
    if begin < 0 or end < 0:
        raise ValueError('A complete statistics block is required: ' + str(path))
    result = {}
    for line in text[begin:end].splitlines():
        fields = line.split()
        if len(fields) >= 2:
            try:
                result[fields[0]] = float(fields[1])
            except ValueError:
                continue
    return result


def collect_run(directory):
    directory = Path(directory)
    experiment = json.loads((directory/'experiment.json').read_text())
    roi = json.loads((directory/'roi.json').read_text())
    if experiment['status'] != 'completed':
        raise ValueError('Run did not complete: ' + str(directory))
    config = configparser.ConfigParser()
    config.read(directory/'config.ini')
    for core, fu_index in enumerate(experiment['float_fu_indices']):
        section = f'system.cpu{core}.executeFuncUnits.funcUnits{fu_index}'
        if section not in config and experiment['cores'] == 1:
            section = f'system.cpu.executeFuncUnits.funcUnits{fu_index}'
        if section not in config:
            raise ValueError('Cannot locate serialized FU configuration: '+section)
        if (config.getint(section, 'opLat'), config.getint(section, 'issueLat')) != (experiment['op_lat'], experiment['issue_lat']):
            raise ValueError('Serialized FU latencies do not match requested case')
    stats = first_stats_block(directory/'stats.txt')
    cycles = roi['roi_ticks']/roi['clock_period_ticks']
    if cycles <= 0:
        raise ValueError('ROI has no elapsed cycles')
    logs = (directory/'console.log').read_text()
    matches = re.findall(r'DAXPY_RESULT threads=(\d+) n=(\d+) repeats=(\d+) control=(\d+) checksum=([\d.eE+-]+) max_error=([\d.eE+-]+) PASS', logs)
    if len(matches) != 1:
        raise ValueError('Expected one checked guest result: ' + str(directory))
    match = matches[0]
    if tuple(map(int, match[:4])) != (experiment['threads'], experiment['n'], experiment['repeats'], int(experiment['control'])):
        raise ValueError('Guest parameters do not match configuration')
    if float(match[5]) > 1e-10:
        raise ValueError('Guest correctness check failed')
    expected = sum((i % 17)/16 + (0 if experiment['control'] else experiment['repeats'])*1.25*(i % 29)/16 for i in range(experiment['n']))
    if not math.isclose(float(match[4]), expected, rel_tol=0, abs_tol=1e-8):
        raise ValueError('Independent checksum mismatch')
    rows = []
    opclasses = set(experiment['float_opclasses'])
    for core in range(experiment['cores']):
        prefixes = [f'system.cpu{core}']
        if experiment['cores'] == 1:
            prefixes.append('system.cpu')
        # One context per core: current gem5 reports retired instructions in
        # commitStats0. Keep the legacy core scalar for older builds. Fetch and
        # execute counters are not substitutes for retired instructions.
        candidates = [(p, p+suffix) for p in prefixes
                      for suffix in ('.commitStats0.numInsts', '.numInsts')]
        selected = next(((p, key) for p, key in candidates if key in stats), None)
        if selected is None:
            raise ValueError('Missing retired instruction counter; checked: '
                             + ', '.join(key for _, key in candidates))
        prefix, instruction_key = selected
        instructions = stats[instruction_key]
        if not math.isfinite(instructions) or instructions <= 0:
            raise ValueError(f'Core {core} did not retire instructions in the ROI')
        # issuedInstType is a per-thread x OpClass vector in MinorCPU.
        # Match only actual vector entries, never total/PDF/distribution summaries.
        issue_entries = {k: v for k, v in stats.items()
                         if k.startswith(prefix+'.') and 'issuedInstType' in k
                         and k.rsplit('::', 1)[-1] in opclasses}
        if not issue_entries:
            raise ValueError('Missing FloatSimd issue counters; inspect the local gem5 statistic names')
        issued = sum(issue_entries.values())
        if not experiment['control'] and issued <= 0:
            raise ValueError('No FloatSimd issues in a DAXPY run')
        rows.append(dict(core=core, retired_instructions=instructions,
                         instruction_counter_key=instruction_key,
                         roi_elapsed_cycles=cycles, ipc=instructions/cycles,
                         cpi=cycles/instructions, float_simd_issues=issued,
                         float_simd_issues_per_cycle=issued/cycles,
                         issue_capacity_utilization=issued*experiment['issue_lat']/cycles,
                         gem5_numCycles=stats.get(prefix+'.numCycles'),
                         issue_counter_keys=';'.join(sorted(issue_entries))))
    result = dict(threads=experiment['threads'], n=experiment['n'], repeats=experiment['repeats'],
                  control=experiment['control'], guest_sha256=experiment['guest_sha256'], op_lat=experiment['op_lat'],
                  issue_lat=experiment['issue_lat'], roi_ticks=roi['roi_ticks'],
                  roi_ms=1000*roi['roi_ticks']/roi['tick_frequency'],
                  whole_process_ms=1000*experiment['final_tick']/roi['tick_frequency'],
                  roi_elapsed_cycles=cycles, checksum=float(match[4]), max_error=float(match[5]),
                  aggregate_ipc=sum(r['ipc'] for r in rows),
                  mean_issue_capacity_utilization=sum(r['issue_capacity_utilization'] for r in rows)/len(rows),
                  output='PASS', directory=str(directory))
    with (directory/'per_core.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    (directory/'metrics.json').write_text(json.dumps(result, indent=2))
    return result


def summarize(root):
    root = Path(root)
    rows = [collect_run(p.parent) for p in sorted(root.glob('*/roi.json'))]
    data = [r for r in rows if not r['control']]
    if not data:
        raise ValueError('No completed DAXPY runs; no results table will be generated')
    if len({(r['n'], r['repeats'], r['guest_sha256']) for r in data}) != 1:
        raise ValueError('One summary must use one binary, N and repetition count')
    baselines = {(r['n'], r['repeats'], r['op_lat'], r['issue_lat']):r['roi_ms']
                 for r in data if r['threads'] == 1}
    controls = {(r['n'], r['repeats'], r['threads']):r['roi_ms']
                for r in rows if r['control']}
    for row in data:
        key = row['n'], row['repeats'], row['op_lat'], row['issue_lat']
        baseline = baselines.get(key)
        row['speedup_same_fu'] = baseline/row['roi_ms'] if baseline is not None else None
        row['parallel_efficiency'] = row['speedup_same_fu']/row['threads'] if baseline is not None else None
        row['empty_control_ms'] = controls.get((row['n'], row['repeats'], row['threads']))
    with (root/'summary.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(data[0]))
        writer.writeheader(); writer.writerows(data)
    (root/'summary.json').write_text(json.dumps(data, indent=2))
    return data


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('results', type=Path)
    args = parser.parse_args()
    rows = summarize(args.results)
    print(f'Checked and summarized {len(rows)} DAXPY cases: {args.results}/summary.csv')
