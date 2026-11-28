"""ARM multicore SE configuration for the opLat + issueLat = 7 sweep.

Run with gem5.opt, not the host Python interpreter. Each core has one context;
all contexts initially refer to ONE Process. gem5 starts its first context and
clone() activates the remaining contexts for pthread workers.
"""
import argparse
import hashlib
import json
from pathlib import Path

import m5
from m5.objects import (
    AddrRange, ArmMinorCPU, Cache, DDR3_1600_8x8, L2XBar, MemCtrl,
    MinorDefaultFloatSimdFU, MinorDefaultFUPool, Process, Root, SEWorkload,
    SrcClockDomain, System, SystemXBar, VoltageDomain,
)

parser = argparse.ArgumentParser()
parser.add_argument('--binary', required=True)
parser.add_argument('--threads', type=int, choices=[1, 2, 4, 8], default=1)
parser.add_argument('--op-lat', type=int, choices=range(1, 7), default=6)
parser.add_argument('--issue-lat', type=int, choices=range(1, 7), default=1)
parser.add_argument('--n', type=int, default=8192)
parser.add_argument('--repeats', type=int, default=16)
parser.add_argument('--control', action='store_true')
parser.add_argument('--hello', action='store_true')
parser.add_argument('--max-ticks', type=int, default=100_000_000_000)
args = parser.parse_args()
if args.op_lat + args.issue_lat != 7:
    parser.error('opLat and issueLat must sum to seven')
if args.n < 1 or args.repeats < 1 or args.max_ticks < 1:
    parser.error('N, repeats, and max-ticks must be positive')
if args.hello and args.threads != 1:
    parser.error('Hello World validation uses one core')
binary = str(Path(args.binary).resolve())
if not Path(binary).is_file():
    parser.error('Guest binary does not exist: ' + binary)

system = System()
system.clk_domain = SrcClockDomain(clock='1GHz', voltage_domain=VoltageDomain())
system.mem_mode = 'timing'
system.mem_ranges = [AddrRange('512MiB')]
system.cache_line_size = 64
system.multi_thread = args.threads > 1
system.cpu = [ArmMinorCPU(cpu_id=i, numThreads=1) for i in range(args.threads)]
system.l2bus = L2XBar()
system.membus = SystemXBar()

class L1(Cache):
    size = '32KiB'
    assoc = 2
    tag_latency = 2
    data_latency = 2
    response_latency = 1
    mshrs = 8
    tgts_per_mshr = 16

class L2(Cache):
    size = '512KiB'
    assoc = 8
    tag_latency = 12
    data_latency = 12
    response_latency = 1
    mshrs = 32
    tgts_per_mshr = 16

system.l2cache = L2()
system.l2cache.cpu_side = system.l2bus.mem_side_ports
system.l2cache.mem_side = system.membus.cpu_side_ports
system.mem_ctrl = MemCtrl(dram=DDR3_1600_8x8())
system.mem_ctrl.dram.range = system.mem_ranges[0]
system.mem_ctrl.port = system.membus.mem_side_ports
system.system_port = system.membus.cpu_side_ports
system.workload = SEWorkload.init_compatible(binary)
process = Process(pid=100)
process.executable = binary
process.cmd = [binary] if args.hello else [binary, str(args.threads), str(args.n),
                                          str(args.repeats), str(int(args.control))]
fu_indices = []
float_opclasses = None
for cpu in system.cpu:
    pool = MinorDefaultFUPool()
    units = list(pool.funcUnits)
    candidates = [i for i, fu in enumerate(units) if isinstance(fu, MinorDefaultFloatSimdFU)]
    if len(candidates) != 1:
        raise RuntimeError('Expected exactly one default FloatSimdFU per core')
    index = candidates[0]
    # Change only the tested latencies. Preserve FU classes, forwarding timings,
    # pool multiplicities, and all other CPU parameters across the sweep.
    units[index].opLat = args.op_lat
    units[index].issueLat = args.issue_lat
    pool.funcUnits = units
    cpu.executeFuncUnits = pool
    fu_indices.append(index)
    current_ops = [str(x.opClass) for x in units[index].opClasses.opClasses]
    if float_opclasses is None:
        float_opclasses = current_ops
    elif current_ops != float_opclasses:
        raise RuntimeError('FloatSimd opcode sets differ between cores')
    cpu.icache = L1(is_read_only=True)
    cpu.dcache = L1()
    cpu.icache_port = cpu.icache.cpu_side
    cpu.dcache_port = cpu.dcache.cpu_side
    cpu.icache.mem_side = system.l2bus.cpu_side_ports
    cpu.dcache.mem_side = system.l2bus.cpu_side_ports
    cpu.createInterruptController()
    cpu.mmu.connectWalkerPorts(system.l2bus.cpu_side_ports, system.l2bus.cpu_side_ports)
    cpu.workload = process
    cpu.createThreads()

root = Root(full_system=False, system=system)
out = Path(m5.options.outdir)
out.mkdir(parents=True, exist_ok=True)
experiment = dict(vars(args), guest_sha256=hashlib.sha256(Path(binary).read_bytes()).hexdigest(), cpu='ArmMinorCPU', cores=args.threads,
                  contexts_per_core=1, shared_process=True, clock='1GHz',
                  l1i='32KiB', l1d='32KiB', shared_l2='512KiB',
                  float_fu_indices=fu_indices, float_opclasses=float_opclasses,
                  roi='start barrier, kernel, end barrier; warmed partitions',
                  synchronization='C11 acquire/release one-shot spin barriers; nonblocking tryjoin polling excluded',
                  consistency='ARM ISA; classic coherent timing caches; SE mode',
                  status='not yet completed')
(out/'experiment.json').write_text(json.dumps(experiment, indent=2))
m5.instantiate()
print(f'CONFIG cores={args.threads} contexts_per_core=1 opLat={args.op_lat} issueLat={args.issue_lat}', flush=True)

def simulate_phase():
    remaining = args.max_ticks - m5.curTick()
    if remaining <= 0:
        raise RuntimeError('Simulation tick limit exceeded')
    return m5.simulate(remaining)

def require_marker(event, phase):
    if 'm5_exit' not in event.getCause():
        raise RuntimeError(f'{phase}: expected ROI marker; got {event.getCause()} code={event.getCode()}')

if not args.hello:
    require_marker(simulate_phase(), 'ROI start')
    start_tick = m5.curTick()
    m5.stats.reset()
    print('ROI_BEGIN tick=' + str(start_tick), flush=True)
    require_marker(simulate_phase(), 'ROI end')
    end_tick = m5.curTick()
    m5.stats.dump()
    # First statistics block is precisely the explicitly delimited region.
    (out/'roi.json').write_text(json.dumps(dict(start_tick=start_tick,
        end_tick=end_tick, roi_ticks=end_tick-start_tick,
        tick_frequency=m5.ticks.fromSeconds(1.0),
        clock_period_ticks=m5.ticks.fromSeconds(1e-9), stats_block=0), indent=2))
    print(f'ROI_END tick={end_tick} elapsed={end_tick-start_tick}', flush=True)
event = simulate_phase()
print(f'FINISHED tick={m5.curTick()} cause={event.getCause()} code={event.getCode()}', flush=True)
if event.getCode() != 0 or 'exiting with last active thread context' not in event.getCause():
    raise RuntimeError('Guest did not terminate successfully')
experiment['status'] = 'completed'
experiment['final_tick'] = m5.curTick()
(out/'experiment.json').write_text(json.dumps(experiment, indent=2))
