"""Record the actual local gem5 revision and FU definitions before execution."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument('--gem5-root', type=Path, default=Path.home()/'gem5')
args = parser.parse_args()
root = args.gem5_root.expanduser().resolve()
sources = [root/'src/cpu/minor/BaseMinorCPU.py', root/'src/cpu/minor/MinorCPU.py']
path = next((p for p in sources if p.is_file() and 'class MinorDefaultFloatSimdFU' in p.read_text()), None)
if path is None:
    raise SystemExit('Could not locate the FloatSimdFU definition; inspect this gem5 version')
text = path.read_text()
sections = {}
for name in ['MinorFU', 'MinorDefaultFloatSimdFU', 'MinorDefaultFUPool']:
    start = text.find('class '+name+'(')
    end = text.find('\nclass ', start+1)
    if start < 0:
        raise SystemExit('Missing class '+name)
    sections[name] = text[start:end if end >= 0 else None]
revision = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'],
                          text=True, capture_output=True, check=True).stdout.strip()
out = Path(__file__).resolve().parents[1]/'evidence'
out.mkdir(exist_ok=True)
(out/'minor_source_excerpt.txt').write_text('\n\n'.join(sections.values()))
(out/'environment.json').write_text(json.dumps(dict(gem5_root=str(root), revision=revision,
    minor_definitions=str(path), definitions_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    platform=platform.platform(), python=platform.python_version()), indent=2))
print('Source:', path)
print('Revision:', revision)
print(sections['MinorDefaultFUPool'])
print('Saved', out/'minor_source_excerpt.txt')
