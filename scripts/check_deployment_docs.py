"""Check deployment/development Markdown links and Bash syntax, without executing blocks."""
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
FILES = [ROOT / name for name in (
    "README.md", "deploy/ubuntu/README.md", "docs/deployment-manual.md",
    "docs/development.md", "docs/deployment-manual-review.md", "docs/release-checklist.md",
)] + sorted((ROOT / "docs/deployment").glob("*.md"))


def anchors(text):
    found, counts = set(re.findall(r'<a\s+(?:id|name)=["\x27]([^"\x27]+)', text)), {}
    text = re.sub(r"^```.*?^```\s*$", "", text, flags=re.M | re.S)
    for title in re.findall(r"^#{1,6}\s+(.+)$", text, re.M):
        slug = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        count = counts.get(slug, 0)
        found.add(slug if not count else f"{slug}-{count}")
        counts[slug] = count + 1
    return found


errors, blocks, links = [], 0, 0
for path in FILES:
    text = path.read_text()
    for number, block in enumerate(re.findall(r"^```bash\n(.*?)^```", text, re.M | re.S), 1):
        blocks += 1
        check = subprocess.run(["bash", "-n"], input=block, text=True, capture_output=True)
        if check.returncode:
            errors.append(f"{path.relative_to(ROOT)} bash block {number}: {check.stderr.strip()}")
    for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
        if re.match(r"[a-zA-Z]+:", target):
            continue
        file, _, fragment = unquote(target).partition("#")
        destination = (path.parent / file).resolve() if file else path
        links += 1
        if not destination.is_file():
            errors.append(f"{path.relative_to(ROOT)}: missing file {target}")
        elif fragment and destination.suffix == ".md" and fragment not in anchors(destination.read_text()):
            errors.append(f"{path.relative_to(ROOT)}: missing anchor {target}")
for error in errors:
    print(error)
print(f"Checked {len(FILES)} documents, {blocks} Bash blocks and {links} local links; {len(errors)} errors.")
sys.exit(bool(errors))
