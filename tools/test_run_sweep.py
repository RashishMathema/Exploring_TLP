"""Resume checks use temporary fixtures, not measured simulation output."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

BEGIN = '---------- Begin Simulation Statistics ----------\n'
END = '---------- End Simulation Statistics   ----------\n'


class ResumeTests(unittest.TestCase):
    def test_reuse_completed_cases_and_reject_changed_binary(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'tools').mkdir(); (root/'bin').mkdir(); (root/'configs').mkdir()
            for name in ['run_sweep.py', 'collect.py']:
                shutil.copy(Path(__file__).parent/name, root/'tools'/name)
            binary = root/'bin/daxpy_arm'; binary.write_bytes(b'unit fixture only')
            digest = hashlib.sha256(binary.read_bytes()).hexdigest()
            gem5 = root/'gem5.opt'; gem5.write_text('nonexecutable: must never be invoked')
            for p in [1, 2, 4, 8]:
                out = root/f'results/smoke/op6_issue1_p{p}'; out.mkdir(parents=True)
                command = [str(gem5), '--outdir='+str(out), str(root/'configs/tlp_minor.py'),
                    '--binary', str(binary), '--threads', str(p), '--op-lat', '6',
                    '--issue-lat', '1', '--n', '257', '--repeats', '2']
                (out/'command.json').write_text(json.dumps(command))
                (out/'experiment.json').write_text(json.dumps(dict(status='completed', threads=p,
                    cores=p, n=257, repeats=2, control=False, op_lat=6, issue_lat=1,
                    guest_sha256=digest, float_fu_indices=[4]*p,
                    float_opclasses=['FloatAdd'], final_tick=4000)))
                (out/'roi.json').write_text(json.dumps(dict(roi_ticks=2000,
                    clock_period_ticks=10, tick_frequency=1e6)))
                (out/'console.log').write_text(f'DAXPY_RESULT threads={p} n=257 repeats=2 control=0 checksum=681.9375 max_error=0 PASS\n')
                config, stats = [], []
                for core in range(p):
                    prefix = 'system.cpu' if p == 1 else f'system.cpu{core}'
                    config.append(f'[{prefix}.executeFuncUnits.funcUnits4]\nopLat=6\nissueLat=1\n')
                    stats.extend([f'{prefix}.commitStats0.numInsts 50\n',
                                  f'{prefix}.issuedInstType_0::FloatAdd 8\n'])
                (out/'config.ini').write_text(''.join(config))
                (out/'stats.txt').write_text(BEGIN+''.join(stats)+END)
            invocation = [sys.executable, str(root/'tools/run_sweep.py'),
                          '--gem5', str(gem5), '--suite', 'smoke', '--resume']
            completed = subprocess.run(invocation, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stdout.count('REUSED PASS'), 4)
            self.assertIn('COMPLETE 4 DAXPY cases', completed.stdout)
            binary.write_bytes(b'changed fixture')
            rejected = subprocess.run(invocation, capture_output=True, text=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn('Guest binary changed', rejected.stderr)
            self.assertIn('DAXPY_RESULT', (root/'results/smoke/op6_issue1_p1/console.log').read_text())


if __name__ == '__main__':
    unittest.main()
