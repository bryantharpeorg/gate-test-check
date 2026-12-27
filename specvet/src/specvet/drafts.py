"""`specvet stories`: one draft per user story of the file that the check of the code reads."""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from . import contention, graph
from .check import SETTINGS, read_settings
from .git import Git
from .report import CheckerError
from .spec import DOCUMENTS, TASKS, Spec


def drafts(repo: str | Path, folder: str, commit: str | None = None) -> list[dict[str, Any]]:
    """Read from a commit, never from the working folder, so that `spec_sha` tells the truth."""
    git = Git(Path(repo).resolve())
    git = Git(Path(git.text("rev-parse", "--show-toplevel")))
    folder = folder.strip("/")
    sha = git.commit(commit or "HEAD")
    if not sha:
        raise CheckerError(f"{commit or 'HEAD'} names no commit")
    with tempfile.TemporaryDirectory(prefix="specvet-") as tmp:
        for path, text in git.read(sha, [SETTINGS, *(f"{folder}/{name}" for name in DOCUMENTS)]).items():
            (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / path).write_text(text, encoding="utf-8")
        settings = Path(tmp) / SETTINGS
        spec = Spec(Path(tmp).resolve(), folder, read_settings(settings if settings.exists() else None))
        nodes = None if spec.unreadable else graph.compile_graph(spec)[0]
        nodes = nodes and contention.order(spec, nodes)[0]
        if not nodes or set(nodes) - set(spec.phases) or any(graph.unassigned(spec, nodes)):
            raise CheckerError(f"{folder} at {sha[:8]} is not a spec that can be built; run `specvet check {folder}`")
    requirements = {r.key: r.text for r in spec.requirements}
    return [{
        "id": f"{spec.name}-{key.lower()}",
        "title": story.title,
        "context": "",
        "brief": "\n\n".join([story.text, *(requirements[name] for name in nodes[key].implements), f"From {TASKS}:\n\n{spec.phase(key).strip()}"]),
        "files": sorted(spec.files[key]),
        "scenarios": [" ".join(scenario.text.split(maxsplit=1)[1].split()) for scenario in story.scenarios],
        "test": "",
        "acceptance": "",
        "spec": folder,
        "spec_sha": sha,
        "after": [f"{spec.name}-{other.lower()}" for other in nodes[key].waits],
    } for key, story in ((story.key, story) for story in spec.stories)]
