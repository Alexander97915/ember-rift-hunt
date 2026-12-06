"""Install painted icons into the original game item definitions before packing."""
from pathlib import Path
import re
import shutil
import sys

root = Path(sys.argv[1])
for source, keys in {
    'equipment.js': ['trainingSword', 'oathSword', 'crownSword'],
    'frontline-gear.js': ['bastionLance', 'dragonLance', 'judgmentCrown'],
}.items():
    script = root / source
    lines = script.read_text().splitlines(keepends=True)
    for key in keys:
        index, = [i for i, line in enumerate(lines) if line.lstrip().startswith(key + ':{name:')]
        asset = Path('assets/gear-painted') / (key + '-v3.webp')
        shutil.copyfile(Path('overlays') / asset, root / asset)
        lines[index] = re.sub(r",asset:'[^']*'", '', lines[index]).replace(
            key + ':{name:', key + ":{asset:'" + str(asset) + "',name:", 1)
    script.write_text(''.join(lines))
