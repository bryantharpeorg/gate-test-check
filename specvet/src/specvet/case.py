"""One opened job: what `check` hands to `judge`, so the judge reads the same files the rules read."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .report import Report, Settings


@dataclass
class Case:
    root: Path  # the folder that was checked: the working folder, or base and commit merged in a temporary one
    repo: Path  # the git repository, for history; the same as root when the working folder is checked
    specs: list[str]  # spec folders from the root, "specs/012-late-fees"
    settings: Settings
    report: Report  # filled by the rules: findings, changed, questions, base, sha
    story: dict[str, Any] = field(default_factory=dict)  # the story file, or empty
    files: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # spec -> story key -> files its tasks name
