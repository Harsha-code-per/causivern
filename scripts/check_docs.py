"""Verify the repository's required onboarding and governance files."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "README.md",
    "AGENTS.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "SECURITY.md",
    "ACCESSIBILITY.md",
    "LICENSE",
    "CHANGELOG.md",
    "docs/requirements.md",
    "docs/architecture.md",
    "docs/zero-cost.md",
    "docs/backlog.md",
    "docs/design.md",
    ".github/CODEOWNERS",
)
for name in REQUIRED:
    path = ROOT / name
    if not path.is_file() or not path.read_text().strip():
        raise SystemExit(f"Missing or empty required file: {name}")
for name in REQUIRED:
    if not name.endswith(".md"):
        continue
    path = ROOT / name
    for target in re.findall(r"\]\(([^)]+)\)", path.read_text()):
        if "://" in target or target.startswith("#"):
            continue
        if not (path.parent / target.split("#", 1)[0]).exists():
            raise SystemExit(f"Broken local link in {name}: {target}")
print("Repository documentation checks passed.")
