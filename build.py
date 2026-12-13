#!/usr/bin/env python3
"""Build dist/statement-analyser.zip for upload (Agensi, claude.ai Skills, other agents).

Usage: python3 build.py           -> runs the tests, then builds the zip
       python3 build.py --no-test -> builds without running tests
The zip holds one top-level folder, statement-analyser/, with SKILL.md at its root.
"""
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL = ROOT / "skills" / "statement-analyser"
DIST = ROOT / "dist"
# Only these go in the zip, so a stray ledger, report, .env or symlink in the folder never ships.
ALLOW = ["SKILL.md", "scripts/*.py", "references/*.md", "assets/*.json", "assets/*.csv"]


def check_skill_md() -> str:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        sys.exit("SKILL.md has no frontmatter")
    front = m.group(1)
    name = re.search(r"^name:\s*(\S+)", front, re.M)
    desc = re.search(r"^description:\s*(.+)$", front, re.M)
    version = re.search(r'^\s+version:\s*"?([\w.]+)"?', front, re.M)
    if not name or name.group(1) != SKILL.name:
        sys.exit("SKILL.md name must match the folder name")
    if not desc or len(desc.group(1)) > 1024:
        sys.exit("SKILL.md description missing or over 1024 characters")
    return version.group(1) if version else "0.0.0"


def main() -> int:
    version = check_skill_md()
    if "--no-test" not in sys.argv:
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"], cwd=ROOT)
        if r.returncode:
            sys.exit("tests failed; zip not built")
    DIST.mkdir(exist_ok=True)
    out = DIST / "statement-analyser.zip"
    files = sorted({p for pattern in ALLOW for p in SKILL.glob(pattern)})
    links = [p for p in files if p.is_symlink()]
    if links:
        sys.exit("refusing to pack symlinks: " + ", ".join(str(p.relative_to(ROOT)) for p in links))
    extra = sorted(str(p.relative_to(SKILL)) for p in SKILL.rglob("*")
                   if p.is_file() and p not in files and "__pycache__" not in p.parts and p.name != ".DS_Store")
    if extra:
        print("left out of the zip (not on the allowlist): " + ", ".join(extra))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, Path(SKILL.name) / p.relative_to(SKILL))
    print(f"built {out.relative_to(ROOT)} (v{version}, {len(files)} files, {out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
