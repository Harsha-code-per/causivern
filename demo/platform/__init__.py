"""Synthetic breakable parcel platform for live demos."""

from .pipeline import (
    DEFAULT_ROOT,
    FAULTS,
    PipelineRun,
    PlatformError,
    break_platform,
    export_dir,
    install_guard,
    reset,
    run_pipeline,
)

__all__ = [
    "DEFAULT_ROOT",
    "FAULTS",
    "PipelineRun",
    "PlatformError",
    "break_platform",
    "export_dir",
    "install_guard",
    "reset",
    "run_pipeline",
]
