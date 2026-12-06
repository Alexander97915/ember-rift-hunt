"""Pack classic deferred scripts while keeping each file's global declaration order."""
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

root = Path(sys.argv[1])
index = root / "index.html"
html = index.read_text()
tag = re.compile(r'<script src="([\w.-]+\.js)(?:\?[^"]*)?" defer></script>')
matches = list(tag.finditer(html))
if not matches or any(html[a.end():b.start()].strip() for a, b in zip(matches, matches[1:])):
    raise ValueError("Expected consecutive classic deferred scripts")

# Keep parsing and execution separate for every original script. Some files test
# whether globals from later scripts already exist, and several wrap earlier APIs.
header = """(function () {
  function run(source) {
    const script = document.createElement('script');
    script.textContent = source;
    document.head.appendChild(script);
    script.remove();
  }
"""
packs = []
lines = []
size = 0
for match in matches:
    name = match[1]
    source = (root / name).read_text()
    if lines and size + len(source) > 900_000:
        packs.append(lines)
        lines = []
        size = 0
    lines.append("  run(" + json.dumps(source + "\n//# sourceURL=" + name, ensure_ascii=False) + ");\n")
    size += len(source)
packs.append(lines)

tags = []
for lines in packs:
    data = (header + "".join(lines) + "})();\n").encode()
    name = "startup-" + sha256(data).hexdigest()[:16] + ".js"
    (root / name).write_bytes(data)
    tags.append(f'<script src="{name}" defer></script>')

index.write_text(html[:matches[0].start()] + "\n".join(tags) + html[matches[-1].end():])
print(f"Packed {len(matches)} startup scripts into {len(tags)} cacheable files")
