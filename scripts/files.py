#!/usr/bin/env python3
"""Fails if docs/files.md forgets a file of this repository, or links to one that doesn't exist."""
import pathlib
import re
import subprocess
import sys

root = pathlib.Path(__file__).resolve().parent.parent
page = root / "docs/files.md"
linked = {(page.parent / m).resolve() for m in re.findall(r"\]\(([^)#:]+)\)", page.read_text())}
names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=root, capture_output=True, text=True, check=True).stdout
files = {root / n for n in names.split("\0") if n and (root / n).exists()}
wrong = [f"not explained: {f.relative_to(root)}" for f in sorted(files - linked)] + [f"doesn't exist: {f}" for f in sorted(linked - files)]
print("\n".join(wrong) or f"All {len(files)} files are explained")
sys.exit(bool(wrong))
