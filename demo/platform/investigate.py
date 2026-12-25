"""Pack the platform's exported folder and run the existing investigator CLI."""

from __future__ import annotations

import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .pipeline import DEFAULT_ROOT, PlatformError, export_dir


@dataclass(frozen=True)
class Investigation:
    archive: Path
    report_dir: Path
    exit_code: int


def investigate(
    root: Path = DEFAULT_ROOT,
    *,
    archive_name: str = "incident.zip",
    report_name: str = "report",
) -> Investigation:
    """Zip only the export folder, then invoke ``python -m causivern_agent``."""
    root = Path(root)
    export = export_dir(root)
    if not (export / "runs" / "history.json").is_file():
        raise PlatformError("nothing to investigate; run the pipeline first")
    archive = root / archive_name
    report_dir = root / report_name
    archive.unlink(missing_ok=True)
    if report_dir.is_symlink() or report_dir.is_file():
        report_dir.unlink()
    elif report_dir.is_dir():
        shutil.rmtree(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(export.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(export)
            if relative.parts and relative.parts[0].startswith("."):
                continue
            bundle.write(path, arcname=relative.as_posix())
    # Imported lazily so resetting and running the platform never imports the agent.
    from causivern_agent.__main__ import main as agent_main

    exit_code = agent_main([str(archive), "--out", str(report_dir)])
    return Investigation(archive=archive, report_dir=report_dir, exit_code=exit_code)
