"""Unit fixtures below test parsing only; they are not simulation results."""
import json
from pathlib import Path
import tempfile
import unittest
from collect import collect_run, first_stats_block

BEGIN = '---------- Begin Simulation Statistics ----------\n'
END = '---------- End Simulation Statistics   ----------\n'


class ParsingTests(unittest.TestCase):
    def test_first_roi_block_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'stats.txt'
            path.write_text(BEGIN+'system.cpu0.numInsts 25\n'+END+BEGIN+'system.cpu0.numInsts 999\n'+END)
            self.assertEqual(first_stats_block(path)['system.cpu0.numInsts'], 25)

    def test_missing_block_is_an_error(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'stats.txt'; path.write_text('not a stats dump')
            with self.assertRaises(ValueError): first_stats_block(path)

    def test_issue_utilization_uses_only_selected_opclasses(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            (out/'experiment.json').write_text(json.dumps(dict(status='completed',threads=1,cores=1,
                n=4,repeats=2,control=False,op_lat=6,issue_lat=1,
                float_opclasses=['FloatMult','FloatAdd'],float_fu_indices=[4],guest_sha256='unit-fixture',final_tick=4000)))
            (out/'config.ini').write_text('[system.cpu0.executeFuncUnits.funcUnits4]\nopLat=6\nissueLat=1\n')
            (out/'roi.json').write_text(json.dumps(dict(roi_ticks=2000,clock_period_ticks=10,tick_frequency=1e6)))
            (out/'console.log').write_text('DAXPY_RESULT threads=1 n=4 repeats=2 control=0 checksum=1.3125 max_error=0 PASS\n')
            (out/'stats.txt').write_text(BEGIN+'system.cpu0.numInsts 50\n'
                'system.cpu0.issuedInstType_0::FloatMult 8\n'
                'system.cpu0.issuedInstType_0::FloatAdd 8\n'
                'system.cpu0.issuedInstType_0::MemRead 100\n'
                'system.cpu0.issuedInstType_0::total 999\n'+END)
            result = collect_run(out)
            self.assertAlmostEqual(result['aggregate_ipc'], .25)
            self.assertAlmostEqual(result['mean_issue_capacity_utilization'], .08)


    def test_modern_commit_counter_on_single_and_multiple_cores(self):
        for cores in (1, 2):
            with self.subTest(cores=cores), tempfile.TemporaryDirectory() as temp:
                out = Path(temp)
                (out/'experiment.json').write_text(json.dumps(dict(status='completed',threads=cores,cores=cores,
                    n=4,repeats=2,control=False,op_lat=6,issue_lat=1,
                    float_opclasses=['FloatMult','FloatAdd'],float_fu_indices=[4]*cores,
                    guest_sha256='unit-fixture',final_tick=4000)))
                (out/'roi.json').write_text(json.dumps(dict(roi_ticks=2000,clock_period_ticks=10,tick_frequency=1e6)))
                (out/'console.log').write_text(f'DAXPY_RESULT threads={cores} n=4 repeats=2 control=0 checksum=1.3125 max_error=0 PASS\n')
                stats, config = [], []
                for core in range(cores):
                    prefix = 'system.cpu' if cores == 1 else f'system.cpu{core}'
                    config.append(f'[{prefix}.executeFuncUnits.funcUnits4]\nopLat=6\nissueLat=1\n')
                    stats.extend([f'{prefix}.commitStats0.numInsts {50+10*core}\n',
                        f'{prefix}.numInsts 999\n', # modern retirement counter takes priority
                        f'{prefix}.fetchStats0.numInsts 777\n',
                        f'{prefix}.issuedInstType_0::FloatMult 8\n',
                        f'{prefix}.issuedInstType_0::FloatAdd 8\n'])
                (out/'config.ini').write_text(''.join(config))
                (out/'stats.txt').write_text(BEGIN+''.join(stats)+END+BEGIN+'simInsts 999999\n'+END)
                result = collect_run(out)
                self.assertAlmostEqual(result['aggregate_ipc'], sum(50+10*i for i in range(cores))/200)
                self.assertAlmostEqual(result['mean_issue_capacity_utilization'], .08)
                self.assertIn('commitStats0.numInsts', (out/'per_core.csv').read_text())


if __name__ == '__main__': unittest.main()
